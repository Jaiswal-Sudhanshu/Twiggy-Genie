import os
import sys

from playwright.sync_api import sync_playwright


def check_activity(page, expected):
    trace = page.locator("#messages .activity").last
    assert not trace.evaluate("el => el.open")
    assert trace.locator("summary").inner_text() == "How Genie helped"
    trace.locator("summary").click()
    assert trace.locator("li").last.inner_text() == expected
    assert not trace.locator("code").count()
    for raw in ("{}", "tool calls", "view_cart", "order_id", "confirmation_id"):
        assert raw not in trace.inner_text()
    trace.locator("summary").click()


with sync_playwright() as p:
    b = p.chromium.launch(
        executable_path=os.getenv("CHROME_BIN"), args=["--no-sandbox"]
    )
    for width in [1366, 390]:
        page = b.new_page(viewport={"width": width, "height": 860})
        page.set_default_timeout(4500)
        page.on("pageerror", lambda e: print(e))
        page.goto(sys.argv[1])
        page.wait_for_selector("#prefs:not(:empty)", state="attached")
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
        for action in ("signup", "login"):
            page.click("#" + action)
            assert page.locator("#authSubmit").get_attribute("value") == action
            page.click("#auth .close")
        page.screenshot(path=f"/tmp/home{width}.png")
        page.locator(".choices button").first.click()
        page.wait_for_selector(".bubble button")
        page.wait_for_selector("#send:enabled")
        print(page.locator("#messages").inner_text())
        page.screenshot(path=f"/tmp/order{width}.png")
        if width == 390:
            assert not page.is_visible("#side")
            page.click("#mobileCart")
            assert page.is_visible("#review")
            assert "Contains" in page.inner_text(
                "#items"
            ) or "No allergens listed" in page.inner_text("#items")
            page.keyboard.press("Escape")
            assert not page.is_visible("#side")
            page.click("#mobileCart")
            page.click("#review")
            page.wait_for_selector("#send:enabled")
            assert not page.is_visible("#side")
        check_activity(page, "Review the total and delivery time")
        assert page.locator(".receipt .food").count() and not page.locator(".tracking").count()
        page.get_by_text("Yes", exact=True).click()
        page.wait_for_selector("text=● PLACED")
        page.wait_for_selector("#send:enabled")
        assert page.locator(".tracking[data-state=PLACED] .ticket-paper").count() == 1
        check_activity(page, "Request order placement")
        page.fill("#q", "cancel" if width == 390 else "cancel order")
        page.click("#send")
        if width == 390:
            page.wait_for_selector("text=Reply yes or no.")
            page.wait_for_selector("#send:enabled")
            page.fill("#q", "yes")
            page.click("#send")
        page.wait_for_selector("text=● CANCELLED")
        page.wait_for_selector("#send:enabled")
        assert page.locator(".tracking").count() == 1
        assert page.locator(".tracking[data-state=CANCELLED] .seal").count() == 1
        assert not page.locator(".tracking .progress").count()
        check_activity(page, "Request cancellation")
        page.click("#ordersBtn")
        page.click("text=View record")
        assert "Void" in page.inner_text("#bill")
        assert not page.is_visible("#orderList .primary")
        page.click("#invoice .close")
        page.click("#pastOrders .close")
        page.evaluate("""() => {
          const order = {order_id: 'ride-test', total: 286};
          showOrder(order, 'PREPARING');
          if (tracking.get(order.order_id).querySelectorAll('.trail').length !== 3)
            throw Error("Missing steam");
          showOrder(order, 'OUT_FOR_DELIVERY');
          const card = tracking.get(order.order_id);
          for (const [selector, count] of [['.wheel', 2], ['.trail', 3]]) {
            const parts = card.querySelectorAll(selector);
            if (parts.length !== count || [...parts].some(part =>
              getComputedStyle(part).animationIterationCount !== 'infinite'))
              throw Error("Missing continuous motion: " + selector);
          }
          showOrder(order, 'DELIVERED');
          if (card.querySelector('.courier, .trail')) throw Error("Scooter still running");
        }""")
        print(width, "passed")
    # Render server states without sending another checkout request.
    page.emulate_media(reduced_motion="reduce")
    page.evaluate("""() => {
      const order = {order_id: 'motion-test', total: 286};
      for (const state of stages) {
        showOrder(order, state);
        const card = tracking.get(order.order_id);
        const art = {PLACED: ".ticket-paper", ACCEPTED: ".bell-dome",
          PREPARING: ".pot-lid", OUT_FOR_DELIVERY: ".courier", DELIVERED: ".doorstep"};
        if (art[state] && !card.querySelector(art[state]))
          throw Error("Missing stage illustration " + state);
        if (card.dataset.state !== state || card.getAnimations({subtree:true}).length)
          throw Error("Incorrect reduced-motion status " + state);
      }
      showOrder(order, "PLACED");
      if (tracking.get(order.order_id).dataset.state !== "DELIVERED")
        throw Error("Late event reverted the order");
      const cancelled = {order_id: 'cancel-test', total: 286};
      showOrder(cancelled, "CANCELLED");
      showOrder(cancelled, "PREPARING");
      const card = tracking.get(cancelled.order_id);
      if (!card.querySelector(".void-slip") || card.dataset.state !== "CANCELLED" || card.getAnimations({subtree:true}).length)
        throw Error("Incorrect cancellation state");
    }""")
    print("Reduced motion and late status events passed")
    assert not page.is_checked("#effects")
    page.check("#effects")
    page.wait_for_function("soundContext?.state === 'running'")
    page.evaluate("""() => {
      const sounds = new Set();
      for (const stage of [...stages, 'CANCELLED']) {
        const samples = renderEffect(soundContext, stage).getChannelData(0);
        const peak = samples.reduce((v, x) => Math.max(v, Math.abs(x)), 0);
        if (!(peak > .01 && peak < 1)) throw Error(stage);
        sounds.add(samples.filter(x => x !== 0).length);
      }
      if (sounds.size !== 6) throw Error("Duplicate sound");
      let count = 0;
      const create = soundContext.createBufferSource.bind(soundContext);
      soundContext.createBufferSource = () => { count++; return create(); };
      const order = {order_id: 'sound-test', total: 286};
      showOrder(order, 'PLACED');
      showOrder(order, 'PLACED');
      showOrder(order, 'ACCEPTED');
      if (count !== 2) throw Error("Unexpected playback count " + count);
    }""")
    page.uncheck("#effects")
    assert page.evaluate("soundContext === null")
    print("Six sound effects, duplicate suppression and mute passed")
    # Exercise integration and failure paths without uploading audio or downloading models.
    for answer in ["1", "place_order"]:
        page = b.new_page(viewport={"width": 360, "height": 800})
        page.on("dialog", lambda d: d.accept())
        page.add_init_script("""
        window.SpeechRecognition=class {
          start(){
            if(window.deny) throw new Error("permission denied");
            this.onresult({results:[[{transcript:"Compare lunch under ₹350"}]]});
            this.onend();
          }
        };
        Object.defineProperty(window,"speechSynthesis",{value:{cancel(){},speak(u){window.readback=u.text}}});
        window.SpeechSynthesisUtterance=class {constructor(text){this.text=text}};
        window.LanguageModel={
          availability:async()=>"available",
          create:async()=>({prompt:async()=>window.answer,destroy(){}})
        };
        """)
        page.goto(sys.argv[1])
        page.wait_for_selector("#prefs:not(:empty)", state="attached")
        page.evaluate("v=>window.answer=v", answer)
        page.click("#mic")
        assert page.input_value("#q") == "Compare lunch under ₹350"
        assert page.locator("#messages").inner_text() == ""
        page.check("#speak")
        page.click("#send")
        page.wait_for_selector(".compare")
        page.wait_for_selector("#send:enabled")
        assert "matching" in page.evaluate("window.readback")
        assert page.locator(".option").count() == 3
        page.click(".compare")
        if answer == "1":
            page.wait_for_selector(".pick")
            assert (
                page.locator(".option")
                .nth(1)
                .evaluate("e=>e.classList.contains('pick')")
            )
        else:
            page.wait_for_selector("text=AI unavailable")
            assert not page.locator(".pick").count()
        assert page.locator("#total").text_content() == "₹0"
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
        page.locator(".option button").nth(1).click()
        page.get_by_text("Yes", exact=True).wait_for()
        page.wait_for_selector("#send:enabled")
        assert page.locator("#count").text_content() == "1 item"
        page.evaluate("window.deny=true")
        page.click("#mic")
        page.wait_for_selector("text=Microphone unavailable")
        assert page.is_enabled("#mic")
        page.close()
    print(
        "Simulated dictation, speech output, microphone denial and model boundary passed"
    )
    # Type a complete multi-turn order without selecting any dish or cuisine.
    page = b.new_page(viewport={"width": 390, "height": 844})
    page.goto(sys.argv[1])
    page.wait_for_selector("#prefs:not(:empty)", state="attached")

    def type_turn(text):
        before = page.locator(".bubble:not(.mine)").count()
        page.fill("#q", text)
        page.press("#q", "Enter")
        page.wait_for_function(
            "n => document.querySelectorAll('.bubble:not(.mine)').length>n && !document.querySelector('#send').disabled",
            arg=before,
            timeout=8000,
        )
        return page.locator(".bubble:not(.mine)").last.inner_text()

    assert "Hey" in type_turn("Hi")
    assert "No problem" in type_turn("none")
    assert page.locator("#messages button").count() == 0
    assert page.locator("#messages li").count() == 0
    assert page.locator("#messages .activity").count() == 0
    assert "budget" in type_turn("Bhai bahut bhook lagi hai")
    assert "matching" in type_turn("200")
    assert "fastest" in type_turn("isme se sabse jaldi konsa aayega?")
    assert page.inner_text("#total") == "₹0"
    assert "Place this order?" in type_turn("wahi kar do")
    assert 0 < int(page.inner_text("#total")[1:]) <= 200
    assert "stopped" in type_turn("no")
    assert "Order placed" not in page.inner_text("#messages")
    page.close()
    print("Keyboard-only Hinglish comparison, selection and decline passed")
    b.close()

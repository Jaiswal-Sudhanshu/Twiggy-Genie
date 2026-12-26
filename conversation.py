"""Small, explicit language rules for conversation outside catalogue matching."""

import re

GREETING = re.compile(
    r"^(?:hey+|h+i+|hello+|hii+|hiya|namaste|namaskar|good morning|good afternoon|good evening|bhai(?:ya)?)"
    r"(?: (?:there|twiggy genie|genie|twiggy|bhai(?:ya)?))?(?=$|[\s,.:!?👋])"
    r"[\s,.:!?👋]*"
)


def opening(text):
    """Strip a greeting for search only. Never convert an utterance to consent."""
    raw = text.lower().replace("’", "'").strip(" .!?")
    raw = re.sub(r"\s+", " ", raw)
    raw = re.sub(r"^नमस्ते", "namaste", raw)
    rest = GREETING.sub("", raw, count=1).strip()
    if not rest or rest in {"how are you", "what's up", "how are you doing"}:
        if raw.startswith(("namaste", "namaskar", "bhai")):
            return (
                "",
                "Namaste! Kya khana chahenge? Aap dish ya budget likh sakte hain.",
            )
        return (
            "",
            "Hey! What are you craving? Type a dish or try “show meals under ₹200”.",
        )
    if rest in {"thanks", "thank you", "thanks genie", "shukriya", "dhanyavaad"}:
        return "", "You’re welcome! I’m here if you need anything else."
    if rest in {"help", "what can you do", "how do i order", "how to order"}:
        return (
            "",
            "Type “show veg meals under ₹200” or name a dish. You can change quantities, review your cart and track your order.",
        )
    if rest != raw and re.fullmatch(
        r"(?:yes|confirm|ha|haan|place it|cancel|order now)\b.*", rest
    ):
        return "", "Please review your cart or type the exact order action you want."
    return rest, None


# Only known tokens are translated. Unknown words stay visible for clarification.
HINDI = {
    "मुझे": "mujhe",
    "बहुत": "bahut",
    "भूख": "bhook",
    "लगी": "lagi",
    "है": "hai",
    "खाना": "khana",
    "चाहिए": "chahiye",
    "कुछ": "kuch",
    "रुपये": "rupaye",
    "रुपए": "rupaye",
    "के": "ke",
    "अंदर": "andar",
    "तक": "tak",
    "में": "mein",
    "कम": "kam",
    "मिर्च": "mirch",
    "शाकाहारी": "veg",
    "वेज": "veg",
    "जैन": "jain",
    "तीखा": "spicy",
    "दिखाओ": "dikhao",
    "बताओ": "batao",
    "बिना": "bina",
    "मूंगफली": "peanut",
    "गेहूं": "wheat",
    "गेहूँ": "wheat",
    "अंडा": "egg",
    "सोया": "soy",
    "दूध": "milk",
    "एलर्जी": "allergy",
    "नहीं": "nahi",
    "से": "se",
    "एक": "one",
    "दो": "two",
    "तीन": "three",
    "मिनट": "minutes",
    "डोसा": "dosa",
    "मसाला": "masala",
    "पनीर": "paneer",
    "बिरयानी": "biryani",
    "इडली": "idli",
    "दाल": "dal",
    "चावल": "rice",
    "और": "and",
    "सस्ता": "cheap",
}


def translate(text):
    text = text.translate(str.maketrans("०१२३४५६७८९।", "0123456789."))
    return re.sub(r"[\u0900-\u0963]+", lambda m: HINDI.get(m[0], m[0]), text)


def small_talk(s):
    if re.fullmatch(
        r"(?:(?:for me|mujhe) )?(?:(?:bahut|bohot|badi) )?bhoo?kh? (?:lagi )?(?:hai|h)",
        s,
    ):
        return "Kuch khana dhoondhte hain! Aapka budget kitna hai?"
    if re.fullmatch(
        r"(?:(?:i am|i'm|im|feeling) )?(?:(?:so|really|very|super) )?(?:hungry|starving)"
        r"|(?:i (?:want|need|would like|wanna)(?: to)? |please )?(?:order )?(?:some |something to eat|a )?(?:food|meal|lunch|dinner|breakfast)?"
        r"|(?:(?:for me|mujhe) )?(?:something )?khana (?:please|chahiye)",
        s,
    ):
        return "What’s your budget for this meal? You can type an amount like ₹200 or tell me a dish."
    return None


def declines(text):
    """Only stand-alone replies. Never swallow a restriction like 'no peanuts'."""
    return (
        re.fullmatch(
            r"(?:no|nope|none|nothing|not now|maybe later|never mind|nevermind|stop|"
            r"none of (?:these|those|them)|nothing (?:for now|right now)|"
            r"not (?:hungry|interested)|(?:i'm |i am )?just (?:looking|browsing)|"
            r"kuch (?:nahi|nahin|nhi)|abhi (?:nahi|nahin|nhi)|nahi|nahin|nhi|कुछ नहीं|अभी नहीं|नहीं)"
            r"(?:,? (?:thanks|thank you|please))?",
            text.strip(" ,.!?।"),
        )
        is not None
    )

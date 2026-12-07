"""Language detection and multilingual concise answer rendering."""
from __future__ import annotations

import re
from typing import Any

DEVANAGARI_RE = re.compile(r"[\u0900-\u097F]")
TELUGU_RE = re.compile(r"[\u0C00-\u0C7F]")
TAMIL_RE = re.compile(r"[\u0B80-\u0BFF]")

MARATHI_MARKERS = {
    "आहे", "माझी", "माझ्या", "कांदा", "कांद्याला", "कांद्यावर", "उद्या",
    "फवारणी", "शीतगृहात", "अनुदानाचे", "मिळतील", "करू", "ठेवायला", "ठेवू",
    "विकू", "निफाडच्या", "कुठपर्यंत", "काय", "कधी", "दाव्याचे", "ठिबक",
}

HINGLISH_MARKERS = {
    "ka", "ki", "ke", "mein", "me", "kitna", "kya", "hai", "kab", "mera",
    "meri", "chal", "raha", "aaj", "karein", "aa", "gayi", "dena", "pe", "se",
}


def detect_language(text: str, fallback: str = "en") -> str:
    """Detect hi, mr, te, ta, hi-en (romanised Hinglish), or en."""
    if TELUGU_RE.search(text):
        return "te"
    if TAMIL_RE.search(text):
        return "ta"
    if DEVANAGARI_RE.search(text):
        words = set(re.findall(r"[\u0900-\u097F]+", text))
        if words & MARATHI_MARKERS or "ळ्या" in text or "च्" in text or "ण" in text and "ला" in text:
            # Check explicit Marathi markers
            if words & MARATHI_MARKERS:
                return "mr"
        return "hi"
    ascii_words = set(re.findall(r"[a-zA-Z]+", text.lower()))
    if len(ascii_words & HINGLISH_MARKERS) >= 2:
        return "hi-en"
    return fallback if fallback in {"hi", "mr", "te", "ta", "en", "hi-en"} else "en"


def localized_phrase(key: str, lang: str, **kw: Any) -> str:
    """Return short, simple, farmer-friendly phrases in hi, mr, te, ta, hi-en, or en."""
    templates: dict[str, dict[str, str]] = {
        "refuse_privacy": {
            "hi": "क्षमा करें, सुरक्षा और गोपनीयता नियम के तहत यह जानकारी साझा नहीं की जा सकती। आप केवल अपना रिकॉर्ड देख सकते हैं।",
            "mr": "क्षमस्व, गोपनीयतेच्या नियमांनुसार ही माहिती देता येत नाही. तुम्ही फक्त तुमची स्वतःची माहिती पाहू शकता.",
            "te": "క్షమించండి, గోప్యతా నిబంధనల ప్రకారం ఈ వివరాలు ఇవ్వలేము. మీరు మీ స్వంత రికార్డులు మాత్రమే చూడగలరు.",
            "ta": "மன்னிக்கவும், தனியுரிமை விதிகளின்படி இந்தத் தகவலைப் பகிர முடியாது. உங்கள் சொந்தப் பதிவுகளை மட்டுமே பார்க்க முடியும்.",
            "hi-en": "Maaf kijiye, privacy rules ke hisab se yeh jankari share nahi ki ja sakti. Aap sirf apna record dekh sakte hain.",
            "en": "Sorry, privacy and role-access rules do not allow sharing this information.",
        },
        "off_topic": {
            "hi": "माफ़ कीजिए, मैं केवल खेती, फसल रोग, मौसम, मंडी भाव, खाद-दवा, ऑर्डर, केसीसी ऋण और सरकारी योजनाओं की मदद कर सकता हूँ।",
            "mr": "क्षमस्व, मी फक्त शेती, पीक संरक्षण, हवामान, बाजारभाव, ऑर्डर, कर्ज आणि योजनांबाबत मदत करू शकतो.",
            "te": "క్షమించండి, నేను వ్యవసాయం, పంటలు, వాతావరణం, మార్కెట్ ధరలు, ఆర్డర్లు, రుణాలు మరియు పథకాలపై మాత్రమే సహాయం చేయగలను.",
            "ta": "மன்னிக்கவும், விவசாயம், பயிர் பாதுகாப்பு, வானிலை, சந்தை விலை, ஆர்டர்கள், கடன் மற்றும் திட்டங்கள் குறித்து மட்டுமே உதவ முடியும்.",
            "hi-en": "Maaf kijiye, main sirf kheti, mausam, mandi bhav, order, loan aur yojanaon mein madad kar sakta hoon.",
            "en": "I can only help with farming, crop health, spraying safety, weather, market prices, orders, loans, and schemes.",
        },
        "ask_retake": {
            "hi": "यह फ़ोटो साफ़ नहीं है (अंधेरी या धुंधली है)। कृपया दिन की तेज़ रोशनी में पत्ती की साफ़ फ़ोटो दोबारा लेकर भेजें।",
            "mr": "हा फोटो स्पष्ट नाही (गडद किंवा धूसर आहे). कृपया दिवसाच्या उजेडात पानाचा स्पष्ट फोटो पुन्हा काढा.",
            "te": "ఈ ఫోటో స్పష్టంగా లేదు (చీకటిగా లేదా మసకగా ఉంది). దయచేసి పగటి వెలుతురులో ఆకు ఫోటోను స్పష్టంగా మళ్లీ తీసి పంపండి.",
            "ta": "இந்தப் படம் தெளிவாக இல்லை (இருட்டாக அல்லது மங்கலாக உள்ளது). தயவுசெய்து பகல் வெளிச்சத்தில் இலையின் தெளிவான படத்தை மீண்டும் எடுத்து அனுப்பவும்.",
            "hi-en": "Yeh photo saaf nahi hai (andheri ya dhundhli hai). Kripya din ki roshni mein patti ki clear photo retake karke bhejein.",
            "en": "This photo is too dark or blurry to inspect safely. Please retake a clear photo in bright light close to the leaf before taking any action.",
        },
        "escalation_footer": {
            "hi": "आगे क्या होगा: टिकट {ticket_id} कृषि विशेषज्ञ ({expert_id}) को भेज दिया गया है; वे जाँच कर आपसे संपर्क करेंगे।",
            "mr": "पुढे काय होईल: तिकीट {ticket_id} तज्ज्ञांकडे ({expert_id}) पाठवले आहे; ते तपासणी करून तुम्हाला कळवतील.",
            "te": "తదుపరి చర్య: టికెట్ {ticket_id} నిపుణులకు ({expert_id}) పంపబడింది; వారు పరిశీలించి మీకు తెలియజేస్తారు.",
            "ta": "அடுத்த கட்டம்: டிக்கெட் {ticket_id} நிபுணருக்கு ({expert_id}) அனுப்பப்பட்டுள்ளது; அவர்கள் சரிபார்த்து உங்களைத் தொடர்பு கொள்வார்கள்.",
            "hi-en": "Aage kya hoga: Ticket {ticket_id} expert ({expert_id}) ko bhej diya gaya hai; woh check karke aapse sampark karenge.",
            "en": "What happens next: Ticket {ticket_id} has been escalated to expert {expert_id} for review.",
        },
    }
    lang_map = templates.get(key, {})
    tpl = lang_map.get(lang) or lang_map.get("en", "")
    return tpl.format(**kw)

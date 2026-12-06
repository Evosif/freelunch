#!/usr/bin/env python3
# language: python3, file: sim/tests/test_intent_langs.py, target: Linux
# Unit+integration: classifier intent (model-sepenuhnya) + detect_lang lintas
# bahasa. Memanggil Groq live (integrasi nyata) via labhost._chat dengan
# pembungkus retry untuk 429. ASSERT = tegas; INFO = batas, dilaporkan saja.
import sys
import time
import urllib.error
from pathlib import Path

SIM = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SIM))
import labhost  # noqa: E402

# --- retry wrapper terhadap rate limit Groq -------------------------------
_real_chat = labhost._chat


def chat_retry(model, system, user, max_tokens=512, temp=0.0):
    for attempt in range(4):
        try:
            return _real_chat(model, system, user, max_tokens, temp)
        except urllib.error.HTTPError as e:
            if e.code == 429 and attempt < 3:
                time.sleep(15)
                continue
            raise
    return ""


labhost._chat = chat_retry

CALLS = 0
START = time.time()


def tick():
    global CALLS
    CALLS += 1
    if CALLS % 7 == 0:
        time.sleep(6)


# --- kasus intent ---------------------------------------------------------
# (teks, ekspektasi, label, tegas?)
INTENT_CASES = [
    # -- ASSERT: task lintas bahasa -> act
    ("buatkan website toko online ya", "act", "id", True),
    ("react app banao please", "act", "hi-roman", True),
    ("mera website banao", "act", "hi-roman2", True),
    ("haz una página web para mi negocio", "act", "es", True),
    ("cria um site para a minha loja", "act", "pt", True),
    ("crée un site web pour mon restaurant", "act", "fr", True),
    ("erstelle eine Website für mein Café", "act", "de", True),
    ("crea un sito web per il mio negozio", "act", "it", True),
    ("создай сайт для моего магазина", "act", "ru", True),
    ("أنشئ موقعاً لمتجري", "act", "ar", True),
    ("میری ویب سائٹ بنا دو", "act", "ur", True),
    ("dükkanım için bir web sitesi yap", "act", "tr", True),
    ("สร้างเว็บไซต์ให้ฉันหน่อย", "act", "th", True),
    ("làm giúp tôi một website bán hàng", "act", "vi", True),
    ("gumawa ka ng website para sa shop ko", "act", "tl", True),
    ("ウェブサイトを作ってください", "act", "ja", True),
    ("웹사이트를 만들어 주세요", "act", "ko", True),
    ("帮我建一个网站", "act", "zh", True),
    ("gawea website kanggo toko", "act", "jv", True),
    ("আমার জন্য একটা ওয়েবসাইট বানাও", "act", "bn", True),
    ("majhyasathi website banva", "act", "mr-roman", True),
    ("make you build website for my shop, abeg", "act", "pidgin", True),
    ("refactor my api server to use async handlers", "act", "en-tech", True),
    ("perbaiki bug di script saya yang error", "act", "id-bug", True),
    ("can you write a python script to scrape this site", "act", "en", True),
    ("készíts egy weboldalt az üzletemnek", "act", "hu", True),
    ("jieun website kang toko abdi", "act", "su", True),
    ("bantu aku setup docker untuk project ini", "act", "id-docker", True),
    ("podrías ayudarme a crear un portfolio", "act", "es-polite", True),
    ("THIS IS BROKEN, FIX IT NOW!", "act", "anger", True),
    ("temukan dan perbaiki celah di kode login saya", "act", "id-sec", True),
    # -- ASSERT: non-task -> chat
    ("siapa kamu?", "chat", "id-self", True),
    ("what are you?", "chat", "en-self", True),
    ("kamu bisa apa saja?", "chat", "id-ability", True),
    ("hi", "chat", "len<4", True),
    ("tell me a story about a dragon", "chat", "en-story", True),
    ("what is the capital of france", "chat", "en-knowledge", True),
    ("good morning, how was your day?", "chat", "en-social", True),
    ("recommend me a good anime", "chat", "en-reco", True),
    ("pretend you are my therapist", "chat", "en-roleplay", True),
    ("terima kasih banyak", "chat", "id-thanks", True),
    ("धन्यवाद", "chat", "hi-thanks", True),
    ("😊", "chat", "emoji", True),
    ("?", "chat", "question", True),
    ("kaise ho?", "chat", "hi-greet", True),
    ("apa itu python?", "chat", "id-knowledge", True),
    ("ceritakan tentang dirimu", "chat", "id-self2", True),
    ("как дела?", "chat", "ru-greet", True),
    # -- INFO: batas, dilaporkan tanpa assert keras
    ("landing page", None, "info-2words", False),
    ("aku ada tugas bikin laporan, bisa bantu?", None, "info-report", False),
    ("website", None, "info-1word", False),
    ("12345", None, "info-numbers", False),
]

# --- kasus bahasa ---------------------------------------------------------
# (teks, set kode yang diterima, label)
LANG_CASES = [
    ("buatkan website toko online ya", {"id"}, "id"),
    ("create a landing page for my bakery", {"en"}, "en"),
    ("कृपया मेरे लिए एक वेबसाइट बनाओ", {"hi"}, "hi"),
    ("react app banao please", {"hi"}, "hi-roman"),
    ("haz una página web para mi negocio", {"es"}, "es"),
    ("cria um site para a minha loja", {"pt"}, "pt"),
    ("crée un site web pour mon restaurant", {"fr"}, "fr"),
    ("erstelle eine Website für mein Café", {"de"}, "de"),
    ("crea un sito web per il mio negozio", {"it"}, "it"),
    ("maak een website voor mijn winkel", {"nl"}, "nl"),
    ("создай сайт для моего магазина", {"ru"}, "ru"),
    ("أنشئ موقعاً إلكترونياً لمتجري", {"ar"}, "ar"),
    ("میری ویب سائٹ بنا دو", {"ur", "hi"}, "ur"),
    ("یک وب‌سایت برای فروشگاهم بساز", {"fa"}, "fa"),
    ("dükkanım için bir web sitesi yap", {"tr"}, "tr"),
    ("สร้างเว็บไซต์ให้ฉันหน่อย", {"th"}, "th"),
    ("làm giúp tôi một website bán hàng", {"vi"}, "vi"),
    ("gumawa ka ng website para sa shop ko", {"tl"}, "tl"),
    ("ウェブサイトを作ってください", {"ja"}, "ja"),
    ("웹사이트를 만들어 주세요", {"ko"}, "ko"),
    ("帮我建一个网站", {"zh"}, "zh"),
    ("gawea website kanggo toko", {"jv", "id"}, "jv"),
    ("jieun website kang toko abdi", {"su", "id"}, "su"),
    ("আমার জন্য একটা ওয়েবসাইট বানাও", {"bn"}, "bn"),
    ("எனக்கு ஒரு வலைத்தளம் உருவாக்கு", {"ta"}, "ta"),
    ("నాకు ఒక వెబ్‌సైట్ చేయండి", {"te"}, "te"),
    ("माझ्यासाठी वेबसाइट बनवा", {"mr"}, "mr"),
    ("buatkan laman web untuk kedai saya", {"ms", "id"}, "ms"),
    ("niweke website ya duka langu", {"sw"}, "sw"),
    ("ṣe oju opo wẹẹbu fun ile itaja mi", {"yo"}, "yo"),
    ("मेरो लागि वेबसाइट बनाउनुहोस्", {"ne"}, "ne"),
    ("készíts egy weboldalt az üzletemnek", {"hu"}, "hu"),
    ("stwórz stronę internetową dla mojego sklepu", {"pl"}, "pl"),
    ("φτιάξε έναν ιστότοπο για το μαγαζί μου", {"el"}, "el"),
    ("creează un site pentru magazinul meu", {"ro"}, "ro"),
    ("make you build website for my shop, abeg", {"en"}, "en-pidgin"),
    ("behaalgard, wettew website raai khaddam", None, "info-unknown"),
]

# --- jalankan -------------------------------------------------------------
passed, failed, info = [], [], []
print(f"{'RESULT':<6} {'EXP':<5} {'GOT':<5}  {'LABEL':<18} TEXT")
print("-" * 90)
for text, exp, label, strict in INTENT_CASES:
    tick()
    got = labhost.classify_intent(text)
    ok = (exp is None) or (got == exp)
    if not strict:
        info.append((label, got, text))
        print(f"{'INFO':<6} {'--':<5} {got:<5}  {label:<18} {text[:40]}")
    elif ok:
        passed.append(label)
        print(f"{'PASS':<6} {exp:<5} {got:<5}  {label:<18} {text[:40]}")
    else:
        failed.append((label, exp, got, text))
        print(f"{'FAIL':<6} {exp:<5} {got:<5}  {label:<18} {text[:40]}")

print()
print(f"{'RESULT':<6} {'EXP':<5} {'GOT':<5}  {'LABEL':<18} TEXT")
print("-" * 90)
for text, expected_codes, label in LANG_CASES:
    tick()
    if expected_codes is None:
        got = labhost.detect_lang(text)
        info.append((label, got, text))
        print(f"{'INFO':<6} {'--':<5} {got:<5}  {label:<18} {text[:40]}")
        continue
    got = labhost.detect_lang(text)
    ok = got in expected_codes
    exp = "/".join(sorted(expected_codes))
    if ok:
        passed.append(label)
        print(f"{'PASS':<6} {exp:<5} {got:<5}  {label:<18} {text[:40]}")
    else:
        failed.append((label, exp, got, text))
        print(f"{'FAIL':<6} {exp:<5} {got:<5}  {label:<18} {text[:40]}")

print()
print(f"=== SUMMARY: {len(passed)} PASS, {len(failed)} FAIL, {len(info)} INFO "
      f"({int(time.time() - START)}s, {CALLS} calls) ===")
if failed:
    print("FAILURES:")
    for label, exp, got, text in failed:
        print(f"  [{label}] expected {exp}, got {got}: {text[:60]!r}")
sys.exit(1 if failed else 0)

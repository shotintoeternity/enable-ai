"""The interface's own words, in the languages a hub offers them in.

Every string a reader sees used to be English written into the markup that laid it out. That
is fine until the reader is not reading English, which for the places these hubs go is the
normal case rather than the exception -- so the words live here, **one row per sentence with
its twelve renderings under it**, and the pages ask for them by name.

The table is key-major rather than language-major because of the job it now has rather than the
job a program wants: none of these translations has been read by a speaker, getting them read
is a row in `TASKS.md`, and a person checking whether one sentence came out right in Urdu
should not have to find it in twelve dictionaries two hundred lines apart. `WORDS` is derived
from it at import for the pages, which read one language at a time.

**This translates the interface, not the answer.** Picking a language changes the hub's own
words: the question the front page asks, the button under the box, the labels over the two
answers, the shelves in the navigation, and the licence a book records. What language a model
writes its answer in is a different problem with a different cost -- it is a change to a prompt
and a measurement of whether the model obeys it -- and it is its own row in `TASKS.md`. A
reader who picks Kiswahili here gets a Kiswahili interface and whatever the model does, and the
page does not pretend otherwise.

**No page says "model" to a reader.** The word names a piece of machinery, and what a reader
has to understand is not that a machine wrote a paragraph -- it is that one of the two answers
can be checked against a book on this hub and the other cannot. So the hub says which of those
it is, in the plainest sentence that is true.

**A choice is carried in the URL and nowhere else.** No cookie, no session, nothing kept on the
reader's side -- the same rule the rest of this interface is built on. `?lang=sw` is the whole
of it, so a language survives a bookmark, the back button and the scriptless reload, and a hub
that is restarted has nothing to forget.

**These translations have not been reviewed by native speakers.** They are written to be plain
rather than clever, because the reader they are for may be reading their second language and is
holding a phone in a room with one bulb. Every one of them should be read by somebody who
speaks it before this is called finished, and that is a row in `TASKS.md` rather than a note
here hoping somebody remembers.
"""

from __future__ import annotations

import unicodedata
from collections import Counter
from urllib.parse import quote

from .message_strings import KEYS as MESSAGE_KEYS, TEXT as MESSAGE_TEXT
from .more_languages import CORE, MORE_LANGUAGES

#: The language a hub speaks when nobody has said otherwise.
DEFAULT_LANGUAGE = "en"

#: What a reader picks from, in the order they see it.
#:
#: **Each language is named in its own script and never in English.** A reader who cannot read
#: the interface cannot read a list of language names written in the interface's language
#: either; `Kiswahili` and `العربية` are recognisable to the person looking for them without
#: reading a word of anything else, and `Swahili` and `Arabic` are not.
#:
#: `dir` is the writing direction of the whole page, not a decoration. Arabic and Urdu are
#: written right to left, and a page laid out left to right with right-to-left words in it is
#: harder to read than one in the wrong language.
#: Whether this hub's model has been measured to write usable prose in a language.
#:
#: **This is a different promise from the interface, and conflating them was a mistake.** A
#: reader who cannot read the navigation cannot use the hub at all; a reader whose model writes
#: clumsy prose can still search, browse, open a book and read it. Withholding the interface
#: because the model is weak punishes somebody for a limitation in a subsystem they were not
#: asking to use.
#:
#: `measurements/wp5-answer-language/` is where these came from: one question per language,
#: asked through the real interface against the whole archive.
ANSWERS_WELL = "measured"     #: Read and found usable.
ANSWERS_BADLY = "poor"        #: Read and found degenerate, or fluent and wrong.
ANSWERS_UNTESTED = "untested"  #: Nobody has asked it anything in this language.

#: The twelve the whole interface is translated into, with their measured answer capability.
FULL_LANGUAGES = (
    {"code": "en", "endonym": "English", "dir": "ltr", "answers": ANSWERS_WELL},
    {"code": "es", "endonym": "Español", "dir": "ltr", "answers": ANSWERS_WELL},
    {"code": "fr", "endonym": "Français", "dir": "ltr", "answers": ANSWERS_UNTESTED},
    {"code": "pt", "endonym": "Português", "dir": "ltr", "answers": ANSWERS_UNTESTED},
    {"code": "ar", "endonym": "العربية", "dir": "rtl", "answers": ANSWERS_WELL},
    {"code": "hi", "endonym": "हिन्दी", "dir": "ltr", "answers": ANSWERS_BADLY},
    {"code": "bn", "endonym": "বাংলা", "dir": "ltr", "answers": ANSWERS_BADLY},
    {"code": "zh", "endonym": "中文", "dir": "ltr", "answers": ANSWERS_UNTESTED},
    {"code": "ru", "endonym": "Русский", "dir": "ltr", "answers": ANSWERS_UNTESTED},
    {"code": "sw", "endonym": "Kiswahili", "dir": "ltr", "answers": ANSWERS_BADLY},
    {"code": "id", "endonym": "Bahasa Indonesia", "dir": "ltr", "answers": ANSWERS_UNTESTED},
    {"code": "ur", "endonym": "اردو", "dir": "rtl", "answers": ANSWERS_BADLY},
)

#: Everything the interface is offered in: the twelve above, plus every language carrying the
#: core in `more_languages`. Ordered so the fully translated ones come first and the rest
#: follow, because a reader scanning a list of scripts for their own is helped by neither
#: alphabetical order nor by having the most complete ones buried.
LANGUAGES = FULL_LANGUAGES + tuple(
    {
        "code": code,
        "endonym": endonym,
        "dir": direction,
        # Nobody has measured any of these, and the page says so rather than implying
        # otherwise. Untested is not the same as bad.
        "answers": ANSWERS_UNTESTED,
    }
    for code, (endonym, direction) in MORE_LANGUAGES.items()
)

LANGUAGE_BY_CODE = {language["code"]: language for language in LANGUAGES}

#: The strings, by language. English is the fallback for any one that is missing, so a
#: half-finished translation shows English words rather than blank space: a reader can work
#: around a word they cannot read and cannot work around a button with nothing on it.
#:
#: `questions` are the four a reader can tap on the front page. They are translated too,
#: because four English sentences under a Kiswahili heading is a page that looks broken -- and
#: because they are the one place a reader learns what the box is for. Tapping one sends a
#: non-English question to the model, which is the seam between this and the answer-language
#: row: the interface keeps its promise and the model's behaviour there is not yet measured.
#: The strings, **one row per sentence rather than one block per language**.
#:
#: This table used to be language-major: twelve dictionaries, each holding every string. That
#: shape is the one a program wants and the wrong one for the job the table now has. None of
#: these translations has been read by a speaker, getting them read is a row in `TASKS.md`, and
#: a person checking whether *No book here says this* came out right in Urdu should not have to
#: find `from_model` in twelve places two hundred lines apart. Here they are on one screen,
#: under the English they were written from.
#:
#: English is the fallback for anything missing, so a half-finished row shows English words
#: rather than blank space: a reader can work around a word they cannot read and cannot work
#: around a button with nothing on it.
STRINGS = {
    # -- The page every reader starts on ----------------------------------------------------
    "skip": {
        "en": "Skip to the page",
        "es": "Ir al contenido",
        "fr": "Aller au contenu",
        "pt": "Ir para o conteúdo",
        "ar": "انتقل إلى المحتوى",
        "hi": "सामग्री पर जाएँ",
        "bn": "মূল অংশে যান",
        "zh": "跳到正文",
        "ru": "Перейти к содержимому",
        "sw": "Rukia yaliyomo",
        "id": "Lompat ke konten",
        "ur": "مواد پر جائیں",
    },
    "language": {
        "en": "Language",
        "es": "Idioma",
        "fr": "Langue",
        "pt": "Idioma",
        "ar": "اللغة",
        "hi": "भाषा",
        "bn": "ভাষা",
        "zh": "语言",
        "ru": "Язык",
        "sw": "Lugha",
        "id": "Bahasa",
        "ur": "زبان",
    },
    "change": {
        "en": "Change",
        "es": "Cambiar",
        "fr": "Changer",
        "pt": "Mudar",
        "ar": "تغيير",
        "hi": "बदलें",
        "bn": "বদলান",
        "zh": "更改",
        "ru": "Сменить",
        "sw": "Badilisha",
        "id": "Ganti",
        "ur": "بدلیں",
    },
    "nav_ask": {
        "en": "Ask",
        "es": "Preguntar",
        "fr": "Demander",
        "pt": "Perguntar",
        "ar": "اسأل",
        "hi": "पूछें",
        "bn": "জিজ্ঞাসা",
        "zh": "提问",
        "ru": "Спросить",
        "sw": "Uliza",
        "id": "Tanya",
        "ur": "پوچھیں",
    },
    "nav_books": {
        "en": "Books",
        "es": "Libros",
        "fr": "Livres",
        "pt": "Livros",
        "ar": "الكتب",
        "hi": "किताबें",
        "bn": "বই",
        "zh": "书籍",
        "ru": "Книги",
        "sw": "Vitabu",
        "id": "Buku",
        "ur": "کتابیں",
    },
    "nav_music": {
        "en": "Music",
        "es": "Música",
        "fr": "Musique",
        "pt": "Música",
        "ar": "الموسيقى",
        "hi": "संगीत",
        "bn": "সংগীত",
        "zh": "音乐",
        "ru": "Музыка",
        "sw": "Muziki",
        "id": "Musik",
        "ur": "موسیقی",
    },
    "nav_film": {
        "en": "Film",
        "es": "Cine",
        "fr": "Films",
        "pt": "Filmes",
        "ar": "الأفلام",
        "hi": "फ़िल्में",
        "bn": "চলচ্চিত্র",
        "zh": "电影",
        "ru": "Фильмы",
        "sw": "Filamu",
        "id": "Film",
        "ur": "فلمیں",
    },
    # The three shelves on the film page (23 December 2026).
    "shelf_feature": {
        "en": "Full-length films",
        "es": "Largometrajes",
        "fr": "Longs métrages",
        "pt": "Longas-metragens",
        "ar": "أفلام طويلة",
        "hi": "पूरी लंबाई की फ़िल्में",
        "bn": "পূর্ণদৈর্ঘ্য চলচ্চিত্র",
        "zh": "长片",
        "ru": "Полнометражные фильмы",
        "sw": "Filamu ndefu",
        "id": "Film panjang",
        "ur": "پوری لمبائی کی فلمیں",
    },
    "shelf_short": {
        "en": "Short films",
        "es": "Cortometrajes",
        "fr": "Courts métrages",
        "pt": "Curtas-metragens",
        "ar": "أفلام قصيرة",
        "hi": "लघु फ़िल्में",
        "bn": "স্বল্পদৈর্ঘ্য চলচ্চিত্র",
        "zh": "短片",
        "ru": "Короткометражные фильмы",
        "sw": "Filamu fupi",
        "id": "Film pendek",
        "ur": "مختصر فلمیں",
    },
    "shelf_cartoon": {
        "en": "Cartoons",
        "es": "Dibujos animados",
        "fr": "Dessins animés",
        "pt": "Desenhos animados",
        "ar": "رسوم متحركة",
        "hi": "कार्टून",
        "bn": "কার্টুন",
        "zh": "动画片",
        "ru": "Мультфильмы",
        "sw": "Katuni",
        "id": "Kartun",
        "ur": "کارٹون",
    },
    "heading": {
        "en": "What do you want to know?",
        "es": "¿Qué quieres saber?",
        "fr": "Que voulez-vous savoir ?",
        "pt": "O que você quer saber?",
        "ar": "ماذا تريد أن تعرف؟",
        "hi": "आप क्या जानना चाहते हैं?",
        "bn": "আপনি কী জানতে চান?",
        "zh": "你想知道什么？",
        "ru": "Что вы хотите узнать?",
        "sw": "Unataka kujua nini?",
        "id": "Apa yang ingin Anda ketahui?",
        "ur": "آپ کیا جاننا چاہتے ہیں؟",
    },
    "hint": {
        "en": "Type anything you want to know below.",
        "es": "Escribe abajo lo que quieras saber.",
        "fr": "Écrivez ci-dessous ce que vous voulez savoir.",
        "pt": "Escreva abaixo o que você quer saber.",
        "ar": "اكتب أدناه ما تريد معرفته.",
        "hi": "नीचे लिखिए कि आप क्या जानना चाहते हैं।",
        "bn": "নিচে লিখুন আপনি কী জানতে চান।",
        "zh": "在下面输入你想知道的事。",
        "ru": "Напишите ниже, что вы хотите узнать.",
        "sw": "Andika hapa chini unachotaka kujua.",
        "id": "Tulis di bawah apa yang ingin Anda ketahui.",
        "ur": "نیچے لکھیے کہ آپ کیا جاننا چاہتے ہیں۔",
    },
    "placeholder": {
        "en": "how do I make drinking water safe",
        "es": "cómo hago que el agua sea segura para beber",
        "fr": "comment rendre l'eau potable",
        "pt": "como tornar a água segura para beber",
        "ar": "كيف أجعل الماء صالحًا للشرب",
        "hi": "पीने का पानी सुरक्षित कैसे बनाएँ",
        "bn": "পানীয় জল নিরাপদ করব কীভাবে",
        "zh": "怎样让饮用水变得安全",
        "ru": "как сделать питьевую воду безопасной",
        "sw": "nitafanyaje maji ya kunywa yawe salama",
        "id": "bagaimana membuat air minum aman",
        "ur": "پینے کا پانی محفوظ کیسے بنائیں",
    },
    "ask": {
        "en": "Ask",
        "es": "Preguntar",
        "fr": "Demander",
        "pt": "Perguntar",
        "ar": "اسأل",
        "hi": "पूछें",
        "bn": "জিজ্ঞাসা করুন",
        "zh": "提问",
        "ru": "Спросить",
        "sw": "Uliza",
        "id": "Tanya",
        "ur": "پوچھیں",
    },
    "examples": {
        "en": "Or tap one of these",
        "es": "O toca una de estas",
        "fr": "Ou touchez l'une de celles-ci",
        "pt": "Ou toque em uma destas",
        "ar": "أو اختر أحد هذه الأسئلة",
        "hi": "या इनमें से कोई एक चुनें",
        "bn": "অথবা এর একটিতে চাপ দিন",
        "zh": "或者点一个",
        "ru": "Или нажмите на один из них",
        "sw": "Au gusa mojawapo ya haya",
        "id": "Atau ketuk salah satu ini",
        "ur": "یا ان میں سے کوئی ایک چنیں",
    },
    "read_books": {
        "en": "Read books",
        "es": "Leer libros",
        "fr": "Lire des livres",
        "pt": "Ler livros",
        "ar": "اقرأ الكتب",
        "hi": "किताबें पढ़ें",
        "bn": "বই পড়ুন",
        "zh": "阅读书籍",
        "ru": "Читать книги",
        "sw": "Soma vitabu",
        "id": "Baca buku",
        "ur": "کتابیں پڑھیں",
    },
    #: The sign-in window a phone opens when it joins a network with no internet. This is the
    #: first sentence a reader ever sees from this hub, and it closes as soon as they leave it,
    #: so it has one job: get the hub's address in front of them before the window vanishes.
    "portal_note": {
        "en": "This page opened in your phone's sign-in window, which closes as soon as you leave it. To keep the books open, type this into your usual browser:",
        "es": "Esta página se abrió en la ventana de inicio de sesión de tu teléfono, que se cierra en cuanto sales de ella. Para no perder los libros, escribe esto en tu navegador de siempre:",
        "fr": "Cette page s'est ouverte dans la fenêtre de connexion de votre téléphone, qui se ferme dès que vous la quittez. Pour garder les livres ouverts, tapez ceci dans votre navigateur habituel :",
        "pt": "Esta página abriu na janela de início de sessão do seu telefone, que se fecha assim que você sai dela. Para manter os livros abertos, escreva isto no seu navegador de sempre:",
        "ar": "\u0641\u064f\u062a\u062d\u062a \u0647\u0630\u0647 \u0627\u0644\u0635\u0641\u062d\u0629 \u0641\u064a \u0646\u0627\u0641\u0630\u0629 \u062a\u0633\u062c\u064a\u0644 \u0627\u0644\u062f\u062e\u0648\u0644 \u0641\u064a \u0647\u0627\u062a\u0641\u0643\u060c \u0648\u0647\u064a \u062a\u064f\u063a\u0644\u0642 \u0628\u0645\u062c\u0631\u062f \u0623\u0646 \u062a\u062e\u0631\u062c \u0645\u0646\u0647\u0627. \u0644\u062a\u0628\u0642\u0649 \u0627\u0644\u0643\u062a\u0628 \u0645\u0641\u062a\u0648\u062d\u0629\u060c \u0627\u0643\u062a\u0628 \u0647\u0630\u0627 \u0641\u064a \u0645\u062a\u0635\u0641\u062d\u0643 \u0627\u0644\u0645\u0639\u062a\u0627\u062f:",
        "hi": "\u092f\u0939 \u092a\u0928\u094d\u0928\u093e \u0906\u092a\u0915\u0947 \u092b\u093c\u094b\u0928 \u0915\u0940 \u0938\u093e\u0907\u0928-\u0907\u0928 \u0916\u093f\u0921\u093c\u0915\u0940 \u092e\u0947\u0902 \u0916\u0941\u0932\u093e \u0939\u0948, \u091c\u094b \u0906\u092a\u0915\u0947 \u092c\u093e\u0939\u0930 \u0928\u093f\u0915\u0932\u0924\u0947 \u0939\u0940 \u092c\u0902\u0926 \u0939\u094b \u091c\u093e\u0924\u0940 \u0939\u0948\u0964 \u0915\u093f\u0924\u093e\u092c\u0947\u0902 \u0916\u0941\u0932\u0940 \u0930\u0916\u0928\u0947 \u0915\u0947 \u0932\u093f\u090f \u0905\u092a\u0928\u0947 \u0906\u092e \u092c\u094d\u0930\u093e\u0909\u091c\u093c\u0930 \u092e\u0947\u0902 \u092f\u0939 \u0932\u093f\u0916\u0947\u0902:",
        "bn": "\u098f\u0987 \u09aa\u09be\u09a4\u09be\u099f\u09bf \u0986\u09aa\u09a8\u09be\u09b0 \u09ab\u09cb\u09a8\u09c7\u09b0 \u09b8\u09be\u0987\u09a8-\u0987\u09a8 \u099c\u09be\u09a8\u09be\u09b2\u09be\u09af\u09bc \u0996\u09c1\u09b2\u09c7\u099b\u09c7, \u09af\u09be \u0986\u09aa\u09a8\u09bf \u09ac\u09c7\u09b0\u09b9\u09b2\u09c7\u0987 \u09ac\u09a8\u09cd\u09a7 \u09b9\u09af\u09bc\u09c7 \u09af\u09be\u09ac\u09c7\u0964 \u09ac\u0987\u0997\u09c1\u09b2\u09bf \u0996\u09cb\u09b2\u09be \u09b0\u09be\u0996\u09a4\u09c7 \u0986\u09aa\u09a8\u09be\u09b0 \u09b8\u09be\u09a7\u09be\u09b0\u09a3 \u09ac\u09cd\u09b0\u09be\u0989\u099c\u09be\u09b0\u09c7 \u098f\u099f\u09bf \u09b2\u09bf\u0996\u09c1\u09a8:",
        "zh": "\u8fd9\u4e2a\u9875\u9762\u662f\u5728\u4f60\u624b\u673a\u7684\u767b\u5f55\u7a97\u53e3\u91cc\u6253\u5f00\u7684\uff0c\u4e00\u79bb\u5f00\u5b83\u5c31\u4f1a\u5173\u3002\u60f3\u7ee7\u7eed\u770b\u4e66\uff0c\u8bf7\u5728\u4f60\u5e73\u5e38\u7528\u7684\u6d4f\u89c8\u5668\u91cc\u8f93\u5165\uff1a",
        "ru": "\u042d\u0442\u0430 \u0441\u0442\u0440\u0430\u043d\u0438\u0446\u0430 \u043e\u0442\u043a\u0440\u044b\u043b\u0430\u0441\u044c \u0432 \u043e\u043a\u043d\u0435 \u0432\u0445\u043e\u0434\u0430 \u0432\u0430\u0448\u0435\u0433\u043e \u0442\u0435\u043b\u0435\u0444\u043e\u043d\u0430, \u043a\u043e\u0442\u043e\u0440\u043e\u0435 \u0437\u0430\u043a\u0440\u044b\u0432\u0430\u0435\u0442\u0441\u044f, \u043a\u0430\u043a \u0442\u043e\u043b\u044c\u043a\u043e \u0432\u044b \u0438\u0437 \u043d\u0435\u0433\u043e \u0432\u044b\u0439\u0434\u0435\u0442\u0435. \u0427\u0442\u043e\u0431\u044b \u043a\u043d\u0438\u0433\u0438 \u043e\u0441\u0442\u0430\u043b\u0438\u0441\u044c \u043e\u0442\u043a\u0440\u044b\u0442\u044b, \u043d\u0430\u0431\u0435\u0440\u0438\u0442\u0435 \u044d\u0442\u043e \u0432 \u043e\u0431\u044b\u0447\u043d\u043e\u043c \u0431\u0440\u0430\u0443\u0437\u0435\u0440\u0435:",
        "sw": "Ukurasa huu ulifunguka katika dirisha la kuingia la simu yako, ambalo hufungwa mara tu unapotoka. Ili vitabu vibaki wazi, andika hii katika kivinjari chako cha kawaida:",
        "id": "Halaman ini terbuka di jendela masuk ponsel Anda, yang tertutup begitu Anda meninggalkannya. Agar buku tetap terbuka, ketik ini di peramban biasa Anda:",
        "ur": "\u06cc\u06c1 \u0635\u0641\u062d\u06c1 \u0622\u067e \u06a9\u06d2 \u0641\u0648\u0646 \u06a9\u06d2 \u0633\u0627\u0626\u0646 \u0627\u0646 \u0648\u0646\u0688\u0648 \u0645\u06cc\u06ba \u06a9\u06be\u0644\u0627 \u06c1\u06d2\u060c \u062c\u0648 \u0622\u067e \u06a9\u06d2 \u0646\u06a9\u0644\u062a\u06d2 \u06c1\u06cc \u0628\u0646\u062f \u06c1\u0648 \u062c\u0627\u062a\u0627 \u06c1\u06d2\u06d4 \u06a9\u062a\u0627\u0628\u06cc\u06ba \u06a9\u06be\u0644\u06cc \u0631\u06a9\u06be\u0646\u06d2 \u06a9\u06d2 \u0644\u06cc\u06d2 \u0627\u067e\u0646\u06d2 \u0639\u0627\u0645 \u0628\u0631\u0627\u0624\u0632\u0631 \u0645\u06cc\u06ba \u06cc\u06c1 \u0644\u06a9\u06be\u06cc\u06ba:",
    },
    #: The four a reader can tap. Translated with the page, because four English sentences
    #: under a heading in another language is a page that looks half-broken -- and because they
    #: are the one place a reader finds out what the box is for.
    "questions": {
        "en": (
            "How do I stop a deep cut from bleeding?",
            "How is soap made from ash and fat?",
            "What should be done for a snake bite?",
            "Why does bread rise?",
        ),
        "es": (
            "¿Cómo detengo la hemorragia de una herida profunda?",
            "¿Cómo se hace jabón con ceniza y grasa?",
            "¿Qué se debe hacer ante la mordedura de una serpiente?",
            "¿Por qué sube el pan?",
        ),
        "fr": (
            "Comment arrêter le saignement d'une plaie profonde ?",
            "Comment fabrique-t-on du savon avec de la cendre et de la graisse ?",
            "Que faire en cas de morsure de serpent ?",
            "Pourquoi le pain lève-t-il ?",
        ),
        "pt": (
            "Como parar o sangramento de um corte profundo?",
            "Como se faz sabão com cinza e gordura?",
            "O que fazer em caso de picada de cobra?",
            "Por que o pão cresce?",
        ),
        "ar": (
            "كيف أوقف نزيف جرح عميق؟",
            "كيف يُصنع الصابون من الرماد والدهن؟",
            "ماذا أفعل عند لدغة الأفعى؟",
            "لماذا ينتفخ الخبز؟",
        ),
        "hi": (
            "गहरे घाव से खून बहना कैसे रोकें?",
            "राख और चर्बी से साबुन कैसे बनता है?",
            "साँप के काटने पर क्या करना चाहिए?",
            "रोटी क्यों फूलती है?",
        ),
        "bn": (
            "গভীর কাটা থেকে রক্তপাত কীভাবে বন্ধ করব?",
            "ছাই আর চর্বি দিয়ে সাবান কীভাবে তৈরি হয়?",
            "সাপে কামড়ালে কী করতে হবে?",
            "রুটি কেন ফোলে?",
        ),
        "zh": (
            "深伤口出血怎么止住？",
            "怎样用草木灰和油脂做肥皂？",
            "被蛇咬了该怎么办？",
            "面包为什么会发起来？",
        ),
        "ru": (
            "Как остановить кровотечение из глубокой раны?",
            "Как из золы и жира делают мыло?",
            "Что делать при укусе змеи?",
            "Почему поднимается хлеб?",
        ),
        "sw": (
            "Ninawezaje kuzuia damu kutoka kwenye jeraha refu?",
            "Sabuni hutengenezwaje kwa majivu na mafuta?",
            "Nifanye nini mtu akiumwa na nyoka?",
            "Kwa nini mkate huvimba?",
        ),
        "id": (
            "Bagaimana menghentikan pendarahan dari luka dalam?",
            "Bagaimana sabun dibuat dari abu dan lemak?",
            "Apa yang harus dilakukan saat digigit ular?",
            "Mengapa roti mengembang?",
        ),
        "ur": (
            "گہرے زخم سے خون بہنا کیسے روکیں؟",
            "راکھ اور چربی سے صابن کیسے بنتا ہے؟",
            "سانپ کے کاٹنے پر کیا کرنا چاہیے؟",
            "روٹی کیوں پھولتی ہے؟",
        ),
    },

    # -- Asking, and the two answers --------------------------------------------------------
    #
    # **Nothing below says "model" to a reader.** The word names a piece of machinery, and the
    # thing a reader has to understand here is not that a machine wrote a paragraph -- it is
    # that one of the two answers can be checked against a book on this hub and the other
    # cannot. So the hub says which of those it is, in the plainest sentence that is true.
    "ask_label": {
        "en": "Ask the books a question",
        "es": "Haz una pregunta a los libros",
        "fr": "Posez une question aux livres",
        "pt": "Faça uma pergunta aos livros",
        "ar": "اطرح سؤالًا على الكتب",
        "hi": "किताबों से एक सवाल पूछें",
        "bn": "বইগুলিকে একটি প্রশ্ন করুন",
        "zh": "向这些书提问",
        "ru": "Задайте вопрос книгам",
        "sw": "Uliza vitabu swali",
        "id": "Ajukan pertanyaan kepada buku",
        "ur": "کتابوں سے ایک سوال پوچھیں",
    },
    "new_question": {
        "en": "Start a new question",
        "es": "Empezar una pregunta nueva",
        "fr": "Poser une nouvelle question",
        "pt": "Começar uma pergunta nova",
        "ar": "ابدأ سؤالًا جديدًا",
        "hi": "नया सवाल शुरू करें",
        "bn": "নতুন প্রশ্ন শুরু করুন",
        "zh": "开始一个新问题",
        "ru": "Задать новый вопрос",
        "sw": "Anza swali jipya",
        "id": "Mulai pertanyaan baru",
        "ur": "نیا سوال شروع کریں",
    },
    "writing": {
        "en": "Writing…",
        "es": "Escribiendo…",
        "fr": "Écriture en cours…",
        "pt": "Escrevendo…",
        "ar": "يكتب…",
        "hi": "लिखा जा रहा है…",
        "bn": "লেখা হচ্ছে…",
        "zh": "正在写…",
        "ru": "Пишется…",
        "sw": "Inaandika…",
        "id": "Sedang menulis…",
        "ur": "لکھا جا رہا ہے…",
    },
    "still_writing": {
        "en": "Still writing…",
        "es": "Sigue escribiendo…",
        "fr": "Écriture toujours en cours…",
        "pt": "Ainda escrevendo…",
        "ar": "ما زال يكتب…",
        "hi": "अभी भी लिखा जा रहा है…",
        "bn": "এখনও লেখা হচ্ছে…",
        "zh": "还在写…",
        "ru": "Всё ещё пишется…",
        "sw": "Bado inaandika…",
        "id": "Masih menulis…",
        "ur": "ابھی بھی لکھا جا رہا ہے…",
    },
    #: The seconds are the hub's, and they are said because a reader who waited a minute
    #: deserves to know it was working rather than stuck.
    "took": {
        "en": "Written on this hub in {0} seconds.",
        "es": "Escrito en este equipo en {0} segundos.",
        "fr": "Écrit sur cet appareil en {0} secondes.",
        "pt": "Escrito neste equipamento em {0} segundos.",
        "ar": "كُتب على هذا الجهاز في {0} ثانية.",
        "hi": "इस डिवाइस पर {0} सेकंड में लिखा गया।",
        "bn": "এই যন্ত্রে {0} সেকেন্ডে লেখা হয়েছে।",
        "zh": "在这台设备上用了 {0} 秒写成。",
        "ru": "Написано на этом устройстве за {0} с.",
        "sw": "Imeandikwa kwenye kifaa hiki kwa sekunde {0}.",
        "id": "Ditulis di perangkat ini dalam {0} detik.",
        "ur": "اس آلے پر {0} سیکنڈ میں لکھا گیا۔",
    },
    "interrupted": {
        "en": "This stopped before it was finished. Asking again will try once more.",
        "es": "Esto se detuvo antes de terminar. Preguntar de nuevo lo intentará otra vez.",
        "fr": "Cela s'est arrêté avant la fin. Redemander fera un nouvel essai.",
        "pt": "Isto parou antes de terminar. Perguntar de novo tentará mais uma vez.",
        "ar": "توقف هذا قبل أن يكتمل. اسأل مرة أخرى ليحاول من جديد.",
        "hi": "यह पूरा होने से पहले रुक गया। दोबारा पूछने पर फिर कोशिश होगी।",
        "bn": "এটি শেষ হওয়ার আগেই থেমে গেছে। আবার জিজ্ঞাসা করলে আরেকবার চেষ্টা হবে।",
        "zh": "还没写完就停了。再问一次会重试。",
        "ru": "Это остановилось, не закончив. Спросите ещё раз, чтобы попробовать снова.",
        "sw": "Hii ilisimama kabla ya kumalizika. Uliza tena ili ijaribu mara nyingine.",
        "id": "Ini berhenti sebelum selesai. Bertanya lagi akan mencoba sekali lagi.",
        "ur": "یہ مکمل ہونے سے پہلے رک گیا۔ دوبارہ پوچھنے پر پھر کوشش ہوگی۔",
    },
    #: The label over an answer no book on this hub backs up. It replaces *From the model*,
    #: which named the machinery; this names what a reader can and cannot check.
    "from_model": {
        "en": "No book here says this",
        "es": "Ningún libro de aquí dice esto",
        "fr": "Aucun livre d'ici ne dit cela",
        "pt": "Nenhum livro daqui diz isto",
        "ar": "لا يقول هذا أي كتاب هنا",
        "hi": "यहाँ की कोई किताब यह नहीं कहती",
        "bn": "এখানকার কোনও বই এটি বলে না",
        "zh": "这里的书都没有这么说",
        "ru": "Ни одна здешняя книга этого не говорит",
        "sw": "Hakuna kitabu hapa kinachosema hivi",
        "id": "Tidak ada buku di sini yang mengatakan ini",
        "ur": "یہاں کی کوئی کتاب یہ نہیں کہتی",
    },
    "from_books": {
        "en": "From the books on this hub",
        "es": "De los libros de este equipo",
        "fr": "D'après les livres de cet appareil",
        "pt": "Dos livros deste equipamento",
        "ar": "من كتب هذا الجهاز",
        "hi": "इस डिवाइस की किताबों से",
        "bn": "এই যন্ত্রের বই থেকে",
        "zh": "来自这台设备上的书",
        "ru": "Из книг на этом устройстве",
        "sw": "Kutoka vitabu vya kifaa hiki",
        "id": "Dari buku-buku di perangkat ini",
        "ur": "اس آلے کی کتابوں سے",
    },
    "checking_books": {
        "en": "Looking for this in the books on this hub…",
        "es": "Buscando esto en los libros de este equipo…",
        "fr": "Recherche dans les livres de cet appareil…",
        "pt": "Procurando isto nos livros deste equipamento…",
        "ar": "يبحث عن هذا في كتب هذا الجهاز…",
        "hi": "इसे इस डिवाइस की किताबों में खोजा जा रहा है…",
        "bn": "এই যন্ত্রের বইয়ে এটি খোঁজা হচ্ছে…",
        "zh": "正在这台设备的书里查找…",
        "ru": "Ищется в книгах на этом устройстве…",
        "sw": "Inatafuta hii katika vitabu vya kifaa hiki…",
        "id": "Mencari ini di buku-buku pada perangkat ini…",
        "ur": "یہ اس آلے کی کتابوں میں تلاش کیا جا رہا ہے…",
    },
    "uncovered": {
        "en": "No book on this hub says this.",
        "es": "Ningún libro de este equipo dice esto.",
        "fr": "Aucun livre de cet appareil ne dit cela.",
        "pt": "Nenhum livro deste equipamento diz isto.",
        "ar": "لا يقول هذا أي كتاب على هذا الجهاز.",
        "hi": "इस डिवाइस की कोई किताब यह नहीं कहती।",
        "bn": "এই যন্ত্রের কোনও বই এটি বলে না।",
        "zh": "这台设备上的书都没有这么说。",
        "ru": "Ни одна книга на этом устройстве этого не говорит.",
        "sw": "Hakuna kitabu kwenye kifaa hiki kinachosema hivi.",
        "id": "Tidak ada buku di perangkat ini yang mengatakan ini.",
        "ur": "اس آلے کی کوئی کتاب یہ نہیں کہتی۔",
    },
    "uncovered_rest": {
        "en": "The answer above was written by this hub itself, and nothing here backs it up.",
        "es": "La respuesta de arriba la escribió este equipo, y nada de aquí la respalda.",
        "fr": "La réponse ci-dessus a été écrite par cet appareil, et rien ici ne la confirme.",
        "pt": "A resposta acima foi escrita por este equipamento, e nada aqui a confirma.",
        "ar": "الإجابة أعلاه كتبها هذا الجهاز، ولا شيء هنا يؤكدها.",
        "hi": "ऊपर का उत्तर इस डिवाइस ने खुद लिखा है, और यहाँ कुछ भी उसकी पुष्टि नहीं करता।",
        "bn": "উপরের উত্তরটি এই যন্ত্র নিজেই লিখেছে, এবং এখানে কিছুই তা সমর্থন করে না।",
        "zh": "上面的回答是这台设备自己写的，这里没有任何东西能证实它。",
        "ru": "Ответ выше написан самим устройством, и ничто здесь его не подтверждает.",
        "sw": "Jibu la juu liliandikwa na kifaa hiki chenyewe, na hakuna kitu hapa kinachokithibitisha.",
        "id": "Jawaban di atas ditulis oleh perangkat ini sendiri, dan tidak ada di sini yang mendukungnya.",
        "ur": "اوپر کا جواب اس آلے نے خود لکھا ہے، اور یہاں کچھ بھی اس کی تصدیق نہیں کرتا۔",
    },
    "no_model": {
        "en": "This hub cannot write answers yet.",
        "es": "Este equipo todavía no puede escribir respuestas.",
        "fr": "Cet appareil ne peut pas encore rédiger de réponses.",
        "pt": "Este equipamento ainda não consegue escrever respostas.",
        "ar": "لا يستطيع هذا الجهاز كتابة إجابات بعد.",
        "hi": "यह डिवाइस अभी उत्तर नहीं लिख सकता।",
        "bn": "এই যন্ত্র এখনও উত্তর লিখতে পারে না।",
        "zh": "这台设备还不能写回答。",
        "ru": "Это устройство пока не умеет писать ответы.",
        "sw": "Kifaa hiki bado hakiwezi kuandika majibu.",
        "id": "Perangkat ini belum dapat menulis jawaban.",
        "ur": "یہ آلہ ابھی جواب نہیں لکھ سکتا۔",
    },
    "no_model_rest": {
        "en": "It can still show you what the books say. This is what your question found.",
        "es": "Aún puede mostrarte lo que dicen los libros. Esto es lo que encontró tu pregunta.",
        "fr": "Il peut toujours vous montrer ce que disent les livres. Voici ce que votre question a trouvé.",
        "pt": "Ainda pode mostrar o que os livros dizem. Isto é o que a sua pergunta encontrou.",
        "ar": "لا يزال بإمكانه أن يريك ما تقوله الكتب. هذا ما وجده سؤالك.",
        "hi": "वह अब भी दिखा सकता है कि किताबें क्या कहती हैं। आपके सवाल को यह मिला।",
        "bn": "এটি এখনও দেখাতে পারে বইগুলি কী বলে। আপনার প্রশ্ন এটি খুঁজে পেয়েছে।",
        "zh": "它仍然可以给你看书上是怎么说的。这是你的问题找到的内容。",
        "ru": "Оно всё ещё может показать, что говорят книги. Вот что нашёл ваш вопрос.",
        "sw": "Bado kinaweza kukuonyesha vitabu vinasema nini. Hiki ndicho swali lako lilipata.",
        "id": "Perangkat ini masih dapat menunjukkan apa kata buku. Inilah yang ditemukan pertanyaan Anda.",
        "ur": "یہ اب بھی دکھا سکتا ہے کہ کتابیں کیا کہتی ہیں۔ آپ کے سوال کو یہ ملا۔",
    },
    "failed": {
        "en": "The answer could not be written.",
        "es": "No se pudo escribir la respuesta.",
        "fr": "La réponse n'a pas pu être rédigée.",
        "pt": "Não foi possível escrever a resposta.",
        "ar": "تعذّرت كتابة الإجابة.",
        "hi": "उत्तर नहीं लिखा जा सका।",
        "bn": "উত্তরটি লেখা যায়নি।",
        "zh": "没能写出回答。",
        "ru": "Ответ не удалось написать.",
        "sw": "Jibu halikuweza kuandikwa.",
        "id": "Jawaban tidak dapat ditulis.",
        "ur": "جواب نہیں لکھا جا سکا۔",
    },
    "failed_rest": {
        "en": "Whatever the books had is below and is unaffected. Asking again will try once more.",
        "es": "Lo que había en los libros está abajo y no se ve afectado. Preguntar de nuevo lo intentará otra vez.",
        "fr": "Ce que les livres avaient est ci-dessous et reste intact. Redemander fera un nouvel essai.",
        "pt": "O que os livros tinham está abaixo e não foi afetado. Perguntar de novo tentará mais uma vez.",
        "ar": "ما وجدته الكتب موجود أدناه ولم يتأثر. اسأل مرة أخرى ليحاول من جديد.",
        "hi": "किताबों में जो मिला वह नीचे है और उस पर कोई असर नहीं पड़ा। दोबारा पूछने पर फिर कोशिश होगी।",
        "bn": "বইয়ে যা পাওয়া গেছে তা নিচে আছে এবং অক্ষত। আবার জিজ্ঞাসা করলে আরেকবার চেষ্টা হবে।",
        "zh": "书里找到的内容在下面，没有受影响。再问一次会重试。",
        "ru": "Найденное в книгах ниже и не затронуто. Спросите ещё раз, чтобы попробовать снова.",
        "sw": "Kile vitabu vilipata kiko chini na hakijaathirika. Uliza tena ili ijaribu mara nyingine.",
        "id": "Apa yang ditemukan buku ada di bawah dan tidak terpengaruh. Bertanya lagi akan mencoba sekali lagi.",
        "ur": "کتابوں میں جو ملا وہ نیچے ہے اور اس پر کوئی اثر نہیں پڑا۔ دوبارہ پوچھنے پر پھر کوشش ہوگی۔",
    },
    #: What a reader is told when nothing on the hub is close enough to quote and no model is
    #: attached to write anything. `ask.py` stores an English version of this in the record for
    #: the API path; the page never reads that one, because a record is cached per question and
    #: served to readers who picked different languages.
    "no_source": {
        "en": "There is nothing here about that.",
        "es": "Aqu\u00ed no hay nada sobre eso.",
        "fr": "Il n'y a rien ici l\u00e0-dessus.",
        "pt": "N\u00e3o h\u00e1 nada aqui sobre isso.",
        "ar": "\u0644\u0627 \u064a\u0648\u062c\u062f \u0634\u064a\u0621 \u0647\u0646\u0627 \u0639\u0646 \u0630\u0644\u0643.",
        "hi": "\u0907\u0938 \u092c\u093e\u0930\u0947 \u092e\u0947\u0902 \u092f\u0939\u093e\u0901 \u0915\u0941\u091b \u0928\u0939\u0940\u0902 \u0939\u0948\u0964",
        "bn": "\u098f \u09ac\u09bf\u09b7\u09af\u09bc\u09c7 \u098f\u0996\u09be\u09a8\u09c7 \u0995\u09bf\u099b\u09c1 \u09a8\u09c7\u0987\u0964",
        "zh": "\u8fd9\u91cc\u6ca1\u6709\u5173\u4e8e\u8fd9\u4e2a\u7684\u5185\u5bb9\u3002",
        "ru": "\u0417\u0434\u0435\u0441\u044c \u043e\u0431 \u044d\u0442\u043e\u043c \u043d\u0438\u0447\u0435\u0433\u043e \u043d\u0435\u0442.",
        "sw": "Hakuna chochote hapa kuhusu hilo.",
        "id": "Tidak ada apa pun di sini tentang itu.",
        "ur": "\u0627\u0633 \u0628\u0627\u0631\u06d2 \u0645\u06cc\u06ba \u06cc\u06c1\u0627\u06ba \u06a9\u0686\u06be \u0646\u06c1\u06cc\u06ba \u06c1\u06d2\u06d4",
    },
    "refusal_why": {
        "en": "Nothing in the books here is close enough to quote, and this hub cannot write an answer of its own.",
        "es": "Nada en los libros de aquí se acerca lo bastante para citarlo, y este equipo no puede escribir una respuesta propia.",
        "fr": "Rien dans les livres d'ici n'est assez proche pour être cité, et cet appareil ne peut pas rédiger sa propre réponse.",
        "pt": "Nada nos livros daqui chega perto o bastante para citar, e este equipamento não consegue escrever uma resposta própria.",
        "ar": "لا شيء في الكتب هنا قريب بما يكفي للاقتباس، وهذا الجهاز لا يستطيع كتابة إجابة من عنده.",
        "hi": "यहाँ की किताबों में कुछ भी इतना करीब नहीं कि उद्धृत किया जाए, और यह डिवाइस अपनी ओर से उत्तर नहीं लिख सकता।",
        "bn": "এখানকার বইয়ে উদ্ধৃত করার মতো যথেষ্ট কাছাকাছি কিছু নেই, এবং এই যন্ত্র নিজে থেকে উত্তর লিখতে পারে না।",
        "zh": "这里的书里没有足够接近、可以引用的内容，这台设备也无法自己写出回答。",
        "ru": "В здешних книгах нет ничего достаточно близкого, чтобы процитировать, а само устройство ответ написать не может.",
        "sw": "Hakuna chochote katika vitabu hapa kilicho karibu vya kutosha kunukuliwa, na kifaa hiki hakiwezi kuandika jibu lake mwenyewe.",
        "id": "Tidak ada dalam buku di sini yang cukup dekat untuk dikutip, dan perangkat ini tidak dapat menulis jawaban sendiri.",
        "ur": "یہاں کی کتابوں میں کچھ بھی اتنا قریب نہیں کہ نقل کیا جائے، اور یہ آلہ اپنی طرف سے جواب نہیں لکھ سکتا۔",
    },
    #: Shown over an answer in a language this hub's model has not been measured to write
    #: well. The interface is offered in far more languages than the model writes well in, and
    #: that gap is stated rather than hidden: the smaller promise, kept.
    "cannot_write": {
        "en": "This hub has not been checked for writing in this language. It can still find books for you.",
        "es": "No se ha comprobado que este equipo escriba en este idioma. Aún puede encontrarte libros.",
        "fr": "Cet appareil n'a pas été vérifié pour écrire dans cette langue. Il peut toujours vous trouver des livres.",
        "pt": "Não foi verificado se este equipamento escreve nesta língua. Ainda pode encontrar livros para si.",
        "ar": "لم يُتحقق من قدرة هذا الجهاز على الكتابة بهذه اللغة. لا يزال بإمكانه إيجاد كتب لك.",
        "hi": "इस डिवाइस की इस भाषा में लिखने की जाँच नहीं हुई है। यह अब भी आपके लिए किताबें ढूँढ सकता है।",
        "bn": "এই ভাষায় লেখার জন্য এই যন্ত্র যাচাই করা হয়নি। এটি এখনও আপনার জন্য বই খুঁজে দিতে পারে।",
        "zh": "这台设备用这种语言写作的能力还没有验证过。它仍然可以为你找书。",
        "ru": "Способность этого устройства писать на этом языке не проверялась. Книги оно всё равно найдёт.",
        "sw": "Kifaa hiki hakijakaguliwa kwa kuandika kwa lugha hii. Bado kinaweza kukutafutia vitabu.",
        "id": "Perangkat ini belum diperiksa untuk menulis dalam bahasa ini. Ia tetap dapat mencarikan buku.",
        "ur": "اس آلے کی اس زبان میں لکھنے کی جانچ نہیں ہوئی۔ یہ اب بھی آپ کے لیے کتابیں ڈھونڈ سکتا ہے۔",
    },
    "where_from": {
        "en": "Where this came from",
        "es": "De dónde salió esto",
        "fr": "D'où cela vient",
        "pt": "De onde isto veio",
        "ar": "من أين جاء هذا",
        "hi": "यह कहाँ से आया",
        "bn": "এটি কোথা থেকে এসেছে",
        "zh": "这是从哪里来的",
        "ru": "Откуда это взято",
        "sw": "Hii imetoka wapi",
        "id": "Dari mana ini berasal",
        "ur": "یہ کہاں سے آیا",
    },
    "closest": {
        "en": "The closest the books came",
        "es": "Lo más cercano que había en los libros",
        "fr": "Ce que les livres avaient de plus proche",
        "pt": "O mais próximo que os livros tinham",
        "ar": "أقرب ما وجدته الكتب",
        "hi": "किताबों में इसके सबसे करीब",
        "bn": "বইয়ে সবচেয়ে কাছাকাছি যা ছিল",
        "zh": "书里最接近的内容",
        "ru": "Самое близкое, что нашлось в книгах",
        "sw": "Kilicho karibu zaidi katika vitabu",
        "id": "Yang paling dekat dari buku-buku",
        "ur": "کتابوں میں اس کے سب سے قریب",
    },
    "found_passages": {
        "en": "What your question found in the books",
        "es": "Lo que tu pregunta encontró en los libros",
        "fr": "Ce que votre question a trouvé dans les livres",
        "pt": "O que a sua pergunta encontrou nos livros",
        "ar": "ما وجده سؤالك في الكتب",
        "hi": "आपके सवाल को किताबों में क्या मिला",
        "bn": "আপনার প্রশ্ন বইয়ে যা খুঁজে পেয়েছে",
        "zh": "你的问题在书里找到的内容",
        "ru": "Что ваш вопрос нашёл в книгах",
        "sw": "Swali lako lilipata nini katika vitabu",
        "id": "Yang ditemukan pertanyaan Anda di dalam buku",
        "ur": "آپ کے سوال کو کتابوں میں کیا ملا",
    },
    "look_in_books": {
        "en": "Look in the books yourself",
        "es": "Busca tú mismo en los libros",
        "fr": "Cherchez vous-même dans les livres",
        "pt": "Procure você mesmo nos livros",
        "ar": "ابحث في الكتب بنفسك",
        "hi": "किताबों में खुद देखें",
        "bn": "নিজে বইয়ে খুঁজে দেখুন",
        "zh": "自己到书里找",
        "ru": "Посмотрите в книгах сами",
        "sw": "Tafuta mwenyewe katika vitabu",
        "id": "Cari sendiri di dalam buku",
        "ur": "کتابوں میں خود دیکھیں",
    },
    "not_searchable": {
        "en": "Nothing on this hub can be searched yet. Books have to be prepared before they can be asked about; you can still read them.",
        "es": "Todavía no se puede buscar nada en este equipo. Los libros deben prepararse antes de poder preguntar sobre ellos; aun así puedes leerlos.",
        "fr": "Rien ne peut encore être cherché sur cet appareil. Les livres doivent être préparés avant qu'on puisse les interroger ; vous pouvez toujours les lire.",
        "pt": "Ainda não é possível pesquisar nada neste equipamento. Os livros precisam ser preparados antes de se poder perguntar sobre eles; você ainda pode lê-los.",
        "ar": "لا يمكن البحث في شيء على هذا الجهاز بعد. يجب تجهيز الكتب قبل السؤال عنها؛ ما زال بإمكانك قراءتها.",
        "hi": "इस डिवाइस पर अभी कुछ भी खोजा नहीं जा सकता। किताबों के बारे में पूछने से पहले उन्हें तैयार करना पड़ता है; पढ़ना अब भी हो सकता है।",
        "bn": "এই যন্ত্রে এখনও কিছু খোঁজা যায় না। বই সম্পর্কে জিজ্ঞাসা করার আগে সেগুলি প্রস্তুত করতে হয়; আপনি এখনও পড়তে পারেন।",
        "zh": "这台设备上还不能搜索。书必须先准备好才能被提问；你仍然可以阅读。",
        "ru": "На этом устройстве пока нельзя ничего искать. Книги нужно подготовить, прежде чем о них можно спрашивать; читать их всё равно можно.",
        "sw": "Hakuna kinachoweza kutafutwa kwenye kifaa hiki bado. Vitabu lazima viandaliwe kabla ya kuulizwa; bado unaweza kuvisoma.",
        "id": "Belum ada yang dapat dicari di perangkat ini. Buku harus disiapkan sebelum dapat ditanyai; Anda tetap bisa membacanya.",
        "ur": "اس آلے پر ابھی کچھ تلاش نہیں کیا جا سکتا۔ کتابوں کے بارے میں پوچھنے سے پہلے انہیں تیار کرنا پڑتا ہے؛ پڑھنا اب بھی ہو سکتا ہے۔",
    },

    # -- Following one answer with another --------------------------------------------------
    #
    # Two labels, and there have to be two: both boxes can be on one page at once, and two
    # boxes carrying the same words is an ambiguity a reader resolves by picking either.
    #: The box under an answer, and now the only one on the page. A conversation has one
    #: thread, so it has one place to continue it.
    "follow_up": {
        "en": "Ask a follow-up",
        "es": "Haz otra pregunta",
        "fr": "Poser une autre question",
        "pt": "Faça outra pergunta",
        "ar": "اسأل سؤالًا آخر",
        "hi": "आगे कुछ और पूछें",
        "bn": "আরও কিছু জিজ্ঞাসা করুন",
        "zh": "继续追问",
        "ru": "Спросить ещё",
        "sw": "Uliza swali lingine",
        "id": "Tanya lagi",
        "ur": "مزید کچھ پوچھیں",
    },
    "follow_answer": {
        "en": "Ask more about this answer",
        "es": "Pregunta más sobre esta respuesta",
        "fr": "En demander plus sur cette réponse",
        "pt": "Pergunte mais sobre esta resposta",
        "ar": "اسأل المزيد عن هذه الإجابة",
        "hi": "इस उत्तर के बारे में और पूछें",
        "bn": "এই উত্তর সম্পর্কে আরও জিজ্ঞাসা করুন",
        "zh": "继续问这个回答",
        "ru": "Спросить ещё об этом ответе",
        "sw": "Uliza zaidi kuhusu jibu hili",
        "id": "Tanya lebih lanjut tentang jawaban ini",
        "ur": "اس جواب کے بارے میں مزید پوچھیں",
    },
    "followed_answer": {
        "en": "Following the answer above",
        "es": "Continúa la respuesta de arriba",
        "fr": "Suite de la réponse ci-dessus",
        "pt": "Continua a resposta acima",
        "ar": "متابعة للإجابة أعلاه",
        "hi": "ऊपर के उत्तर के आगे",
        "bn": "উপরের উত্তরের ধারাবাহিকতায়",
        "zh": "接着上面的回答",
        "ru": "Продолжение ответа выше",
        "sw": "Kuendeleza jibu la juu",
        "id": "Melanjutkan jawaban di atas",
        "ur": "اوپر کے جواب کے تسلسل میں",
    },
    "followed_books": {
        "en": "Following what the books said",
        "es": "Continúa lo que dijeron los libros",
        "fr": "Suite de ce que disaient les livres",
        "pt": "Continua o que os livros disseram",
        "ar": "متابعة لما قالته الكتب",
        "hi": "किताबों ने जो कहा उसके आगे",
        "bn": "বইগুলি যা বলেছে তার ধারাবাহিকতায়",
        "zh": "接着书上说的",
        "ru": "Продолжение того, что сказали книги",
        "sw": "Kuendeleza yale vitabu vilivyosema",
        "id": "Melanjutkan apa kata buku",
        "ur": "کتابوں نے جو کہا اس کے تسلسل میں",
    },
    "follow_placeholder": {
        "en": "what about for a child?",
        "es": "¿y para un niño?",
        "fr": "et pour un enfant ?",
        "pt": "e para uma criança?",
        "ar": "وماذا عن الطفل؟",
        "hi": "और बच्चे के लिए?",
        "bn": "আর শিশুর জন্য?",
        "zh": "那孩子呢？",
        "ru": "а если это ребёнок?",
        "sw": "je, kwa mtoto?",
        "id": "kalau untuk anak-anak?",
        "ur": "اور بچے کے لیے؟",
    },
    "earlier": {
        "en": "Earlier in this conversation",
        "es": "Antes en esta conversación",
        "fr": "Plus tôt dans cette conversation",
        "pt": "Antes nesta conversa",
        "ar": "سابقًا في هذه المحادثة",
        "hi": "इस बातचीत में पहले",
        "bn": "এই আলাপে আগে",
        "zh": "这段对话的前面",
        "ru": "Ранее в этом разговоре",
        "sw": "Mapema katika mazungumzo haya",
        "id": "Sebelumnya dalam percakapan ini",
        "ur": "اس گفتگو میں پہلے",
    },
    "forgotten": {
        "en": "This hub no longer has the answer you were following, so this was answered as a new question. Ask it again with the earlier question inside it.",
        "es": "Este equipo ya no tiene la respuesta que seguías, así que esto se respondió como una pregunta nueva. Vuelve a preguntarlo incluyendo la pregunta anterior.",
        "fr": "Cet appareil n'a plus la réponse que vous suiviez : ceci a donc été traité comme une nouvelle question. Reposez-la en y incluant la question précédente.",
        "pt": "Este equipamento já não tem a resposta que você seguia, por isso isto foi respondido como uma pergunta nova. Pergunte de novo incluindo a pergunta anterior.",
        "ar": "لم يعد هذا الجهاز يحتفظ بالإجابة التي كنت تتابعها، فأُجيب هذا كسؤال جديد. اسأله مرة أخرى متضمنًا السؤال السابق.",
        "hi": "इस डिवाइस के पास वह उत्तर अब नहीं है जिसके आप आगे पूछ रहे थे, इसलिए इसे नए सवाल की तरह उत्तर दिया गया। पिछला सवाल इसमें जोड़कर दोबारा पूछें।",
        "bn": "আপনি যে উত্তরটির সূত্রে জিজ্ঞাসা করছিলেন এই যন্ত্রে তা আর নেই, তাই এটিকে নতুন প্রশ্ন হিসেবে উত্তর দেওয়া হয়েছে। আগের প্রশ্নটি সঙ্গে জুড়ে আবার জিজ্ঞাসা করুন।",
        "zh": "这台设备上已经没有你之前跟着问的那个回答了，所以这被当作新问题来回答。把前一个问题也写进去再问一次。",
        "ru": "На этом устройстве больше нет ответа, который вы продолжали, поэтому это было отвечено как новый вопрос. Задайте его снова, включив прежний вопрос.",
        "sw": "Kifaa hiki hakina tena jibu ulilokuwa unaliendeleza, kwa hivyo hili lilijibiwa kama swali jipya. Uliza tena ukiweka swali la awali ndani yake.",
        "id": "Perangkat ini tidak lagi menyimpan jawaban yang Anda lanjutkan, jadi ini dijawab sebagai pertanyaan baru. Tanyakan lagi dengan menyertakan pertanyaan sebelumnya.",
        "ur": "اس آلے کے پاس وہ جواب اب نہیں ہے جس کے تسلسل میں آپ پوچھ رہے تھے، اس لیے اسے نئے سوال کی طرح جواب دیا گیا۔ پچھلا سوال شامل کر کے دوبارہ پوچھیں۔",
    },
    #: What the hub keeps, and both halves of it are true and load-bearing: it holds only the
    #: last `{0}` questions asked by anybody, and it holds none of them through a restart.
    "keeping": {
        "en": "This hub keeps only the last {0} questions anyone asked, and none of them once it is switched off.",
        "es": "Este equipo solo guarda las últimas {0} preguntas que alguien hizo, y ninguna cuando se apaga.",
        "fr": "Cet appareil ne garde que les {0} dernières questions posées par n'importe qui, et aucune une fois éteint.",
        "pt": "Este equipamento guarda apenas as últimas {0} perguntas feitas por alguém, e nenhuma quando é desligado.",
        "ar": "يحتفظ هذا الجهاز بآخر {0} أسئلة طرحها أي شخص فقط، ولا يحتفظ بأي منها بعد إطفائه.",
        "hi": "यह डिवाइस किसी के भी पूछे हुए सिर्फ़ आख़िरी {0} सवाल रखता है, और बंद होने पर एक भी नहीं।",
        "bn": "এই যন্ত্র যে কারও জিজ্ঞাসা করা শেষ {0}টি প্রশ্নই কেবল রাখে, আর বন্ধ হয়ে গেলে একটিও নয়।",
        "zh": "这台设备只保留任何人问的最近 {0} 个问题，一关机就全都不留。",
        "ru": "Это устройство хранит лишь последние {0} вопросов, заданных кем угодно, и ни одного после выключения.",
        "sw": "Kifaa hiki huhifadhi maswali {0} ya mwisho tu aliyouliza yeyote, na hakuna hata moja kikizimwa.",
        "id": "Perangkat ini hanya menyimpan {0} pertanyaan terakhir dari siapa pun, dan tidak satu pun setelah dimatikan.",
        "ur": "یہ آلہ کسی کے بھی پوچھے ہوئے صرف آخری {0} سوال رکھتا ہے، اور بند ہونے پر ایک بھی نہیں۔",
    },

    # -- The books themselves ---------------------------------------------------------------
    "find_label": {
        "en": "Search the words in the books themselves",
        "es": "Busca las palabras dentro de los propios libros",
        "fr": "Cherchez les mots dans les livres eux-mêmes",
        "pt": "Busque as palavras dentro dos próprios livros",
        "ar": "ابحث عن الكلمات داخل الكتب نفسها",
        "hi": "शब्दों को किताबों के भीतर ही खोजें",
        "bn": "শব্দগুলি বইয়ের ভিতরেই খুঁজুন",
        "zh": "在书里直接搜索词句",
        "ru": "Искать слова в самих книгах",
        "sw": "Tafuta maneno ndani ya vitabu vyenyewe",
        "id": "Cari kata-kata di dalam bukunya langsung",
        "ur": "الفاظ کو کتابوں کے اندر ہی تلاش کریں",
    },
    "find": {
        "en": "Search",
        "es": "Buscar",
        "fr": "Chercher",
        "pt": "Buscar",
        "ar": "ابحث",
        "hi": "खोजें",
        "bn": "খুঁজুন",
        "zh": "搜索",
        "ru": "Искать",
        "sw": "Tafuta",
        "id": "Cari",
        "ur": "تلاش کریں",
    },
    "find_placeholder": {
        "en": "splint a broken arm",
        "es": "entablillar un brazo roto",
        "fr": "attelle pour un bras cassé",
        "pt": "talas para um braço quebrado",
        "ar": "تجبير ذراع مكسورة",
        "hi": "टूटी बाँह पर पट्टी बाँधना",
        "bn": "ভাঙা হাতে বাতা বাঁধা",
        "zh": "给断臂上夹板",
        "ru": "шина на сломанную руку",
        "sw": "kufunga mkono uliovunjika",
        "id": "membidai lengan patah",
        "ur": "ٹوٹے بازو پر کھپچی باندھنا",
    },
    "empty_collection": {
        "en": "Nothing in this collection",
        "es": "Nada en esta colección",
        "fr": "Rien dans cette collection",
        "pt": "Nada nesta coleção",
        "ar": "لا شيء في هذه المجموعة",
        "hi": "इस संग्रह में कुछ नहीं",
        "bn": "এই সংগ্রহে কিছু নেই",
        "zh": "这个合集里没有东西",
        "ru": "В этой подборке ничего нет",
        "sw": "Hakuna kitu katika mkusanyiko huu",
        "id": "Tidak ada apa pun dalam koleksi ini",
        "ur": "اس مجموعے میں کچھ نہیں",
    },
    # Two sentences rather than one with the noun substituted into it. "There is no {music}
    # here yet" is one English sentence with a hole in it, and the hole does not survive a
    # language that inflects the noun after a negation -- which is most of them.
    "music_none": {
        "en": "There is no music on this hub yet.",
        "es": "Todavía no hay música en este equipo.",
        "fr": "Il n'y a pas encore de musique sur cet appareil.",
        "pt": "Ainda não há música neste equipamento.",
        "ar": "لا توجد موسيقى على هذا الجهاز بعد.",
        "hi": "इस डिवाइस पर अभी कोई संगीत नहीं है।",
        "bn": "এই যন্ত্রে এখনও কোনও গান নেই।",
        "zh": "这台设备上还没有音乐。",
        "ru": "На этом устройстве пока нет музыки.",
        "sw": "Bado hakuna muziki kwenye kifaa hiki.",
        "id": "Belum ada musik di perangkat ini.",
        "ur": "اس آلے پر ابھی کوئی موسیقی نہیں ہے۔",
    },
    "film_none": {
        "en": "There is no film on this hub yet.",
        "es": "Todavía no hay películas en este equipo.",
        "fr": "Il n'y a pas encore de films sur cet appareil.",
        "pt": "Ainda não há filmes neste equipamento.",
        "ar": "لا توجد أفلام على هذا الجهاز بعد.",
        "hi": "इस डिवाइस पर अभी कोई फ़िल्म नहीं है।",
        "bn": "এই যন্ত্রে এখনও কোনও চলচ্চিত্র নেই।",
        "zh": "这台设备上还没有影片。",
        "ru": "На этом устройстве пока нет фильмов.",
        "sw": "Bado hakuna filamu kwenye kifaa hiki.",
        "id": "Belum ada film di perangkat ini.",
        "ur": "اس آلے پر ابھی کوئی فلم نہیں ہے۔",
    },
    # The fallback inside <audio> and <video>. A browser that can play the file never renders
    # this; one that cannot renders it instead of a control that does nothing, which is the
    # same rule the answer page follows about boxes that do not work.
    "player_unsupported": {
        "en": "This phone cannot play this file.",
        "es": "Este teléfono no puede reproducir este archivo.",
        "fr": "Ce téléphone ne peut pas lire ce fichier.",
        "pt": "Este telefone não consegue reproduzir este ficheiro.",
        "ar": "لا يستطيع هذا الهاتف تشغيل هذا الملف.",
        "hi": "यह फ़ोन इस फ़ाइल को नहीं चला सकता।",
        "bn": "এই ফোন এই ফাইলটি চালাতে পারে না।",
        "zh": "这台手机无法播放这个文件。",
        "ru": "Этот телефон не может воспроизвести этот файл.",
        "sw": "Simu hii haiwezi kucheza faili hili.",
        "id": "Ponsel ini tidak bisa memutar berkas ini.",
        "ur": "یہ فون یہ فائل نہیں چلا سکتا۔",
    },
    "empty_hub": {
        "en": "Nothing has been copied onto this hub yet. A hub arrives empty and is filled from a memory stick, so this is what a new one looks like rather than a fault.",
        "es": "Todavía no se ha copiado nada en este equipo. Un equipo llega vacío y se llena desde una memoria USB, así que así es como se ve uno nuevo y no es una avería.",
        "fr": "Rien n'a encore été copié sur cet appareil. Un appareil arrive vide et se remplit depuis une clé USB : c'est donc l'aspect d'un appareil neuf et non une panne.",
        "pt": "Ainda não foi copiado nada para este equipamento. Um equipamento chega vazio e é preenchido a partir de um pendrive, então é assim que um novo se parece e não é uma falha.",
        "ar": "لم يُنسخ شيء إلى هذا الجهاز بعد. يصل الجهاز فارغًا ويُملأ من ذاكرة محمولة، فهذا شكل الجهاز الجديد وليس عطلًا.",
        "hi": "इस डिवाइस पर अभी कुछ भी कॉपी नहीं किया गया है। डिवाइस खाली आता है और मेमोरी स्टिक से भरा जाता है, तो नया डिवाइस ऐसा ही दिखता है — यह खराबी नहीं है।",
        "bn": "এই যন্ত্রে এখনও কিছু কপি করা হয়নি। যন্ত্রটি খালি আসে এবং মেমরি স্টিক থেকে ভরা হয়, তাই নতুন যন্ত্র এমনই দেখায় — এটি ত্রুটি নয়।",
        "zh": "还没有任何东西被拷到这台设备上。设备到手时是空的，要用U盘装内容，所以新设备就是这个样子，不是坏了。",
        "ru": "На это устройство ещё ничего не скопировано. Устройство приходит пустым и наполняется с флешки, так что новое выглядит именно так — это не поломка.",
        "sw": "Hakuna kilichonakiliwa kwenye kifaa hiki bado. Kifaa hufika kikiwa kitupu na hujazwa kutoka kwenye kijiti cha kumbukumbu, kwa hivyo hivi ndivyo kipya kinavyoonekana — si hitilafu.",
        "id": "Belum ada yang disalin ke perangkat ini. Perangkat datang kosong dan diisi dari flash disk, jadi beginilah tampilan yang baru — bukan kerusakan.",
        "ur": "اس آلے پر ابھی کچھ بھی نقل نہیں کیا گیا۔ آلہ خالی آتا ہے اور میموری اسٹک سے بھرا جاتا ہے، تو نیا آلہ ایسا ہی لگتا ہے — یہ خرابی نہیں۔",
    },
    "back_to_library": {
        "en": "Back to the books",
        "es": "Volver a los libros",
        "fr": "Retour aux livres",
        "pt": "Voltar aos livros",
        "ar": "العودة إلى الكتب",
        "hi": "किताबों पर वापस",
        "bn": "বইয়ে ফিরে যান",
        "zh": "回到书籍",
        "ru": "Назад к книгам",
        "sw": "Rudi kwenye vitabu",
        "id": "Kembali ke buku",
        "ur": "کتابوں پر واپس",
    },
    "title_missing": {
        "en": "This title is in the list, but its file is not on the hub.",
        "es": "Este título está en la lista, pero su archivo no está en el equipo.",
        "fr": "Ce titre figure dans la liste, mais son fichier n'est pas sur l'appareil.",
        "pt": "Este título está na lista, mas o seu ficheiro não está no equipamento.",
        "ar": "هذا العنوان مدرج في القائمة، لكن ملفه ليس على الجهاز.",
        "hi": "यह शीर्षक सूची में है, पर इसकी फ़ाइल डिवाइस पर नहीं है।",
        "bn": "এই শিরোনামটি তালিকায় আছে, কিন্তু এর ফাইল যন্ত্রে নেই।",
        "zh": "这个书名在目录里，但它的文件不在设备上。",
        "ru": "Это название есть в списке, но его файла на устройстве нет.",
        "sw": "Kichwa hiki kipo kwenye orodha, lakini faili yake haiko kwenye kifaa.",
        "id": "Judul ini ada dalam daftar, tetapi berkasnya tidak ada di perangkat.",
        "ur": "یہ عنوان فہرست میں ہے، مگر اس کی فائل آلے پر نہیں ہے۔",
    },
    "title_unreadable": {
        "en": "This title is stored in a form this page cannot open yet.",
        "es": "Este título está guardado en un formato que esta página aún no puede abrir.",
        "fr": "Ce titre est enregistré dans un format que cette page ne sait pas encore ouvrir.",
        "pt": "Este título está guardado num formato que esta página ainda não consegue abrir.",
        "ar": "هذا العنوان مخزَّن بصيغة لا تستطيع هذه الصفحة فتحها بعد.",
        "hi": "यह शीर्षक ऐसे रूप में रखा है जिसे यह पन्ना अभी खोल नहीं सकता।",
        "bn": "এই শিরোনামটি এমন রূপে রাখা যা এই পাতাটি এখনও খুলতে পারে না।",
        "zh": "这个书名的存放格式，这个页面还打不开。",
        "ru": "Это название хранится в формате, который эта страница пока не открывает.",
        "sw": "Kichwa hiki kimehifadhiwa katika muundo ambao ukurasa huu bado hauwezi kuufungua.",
        "id": "Judul ini disimpan dalam bentuk yang belum dapat dibuka halaman ini.",
        "ur": "یہ عنوان ایسی شکل میں محفوظ ہے جسے یہ صفحہ ابھی کھول نہیں سکتا۔",
    },

    # -- Searching the books, with the reader holding the words ------------------------------
    #
    # **Translated on 23 August 2026, and it was the last English page on the hub.** It was
    # left until last on purpose -- it is the page for a reader who wants to hold the words
    # themselves rather than the one every reader lands on -- and leaving it there meant fifty
    # English words underneath a navigation in the reader's own language, which reads as a page
    # that failed to load rather than as a page nobody has got to yet.
    #
    # Two things were rewritten in English on the way through, because they could not be
    # translated as they stood:
    #
    #  - **The count sentence was split in two.** It used to be assembled from *Only 3 passages
    #    has all of* plus *the words, so this also shows...*, which is one sentence built from
    #    two fragments in English word order. There is no language this survives. The count is
    #    now a whole sentence of its own and what follows it is another, so each can be written
    #    the way its own language writes it.
    #  - **The example went.** *so `lockjaw` finds what `tetanus prophylaxis` may not* is a good
    #    sentence and it is two English medical words. Choosing the equivalent pair in Bengali
    #    is not translation, it is authorship, and getting it wrong teaches a reader the wrong
    #    word for a disease. The advice survives without the example.
    "search_title": {
        "en": "Search the books",
        "es": "Buscar en los libros",
        "fr": "Chercher dans les livres",
        "pt": "Procurar nos livros",
        "ar": "ابحث في الكتب",
        "hi": "किताबों में खोजें",
        "bn": "বইয়ে খুঁজুন",
        "zh": "在书里搜索",
        "ru": "Искать в книгах",
        "sw": "Tafuta katika vitabu",
        "id": "Cari di dalam buku",
        "ur": "کتابوں میں تلاش کریں",
    },
    "search_lede": {
        "en": "This searches the words inside the books, not their titles. Type the words you would expect to find in the passage you are looking for. Nothing is written for you here, so there is nothing to wait for.",
        "es": "Esto busca las palabras dentro de los libros, no sus títulos. Escribe las palabras que esperarías encontrar en el pasaje que buscas. Aquí no se escribe nada por ti, así que no hay nada que esperar.",
        "fr": "Ceci cherche les mots à l'intérieur des livres, pas leurs titres. Écrivez les mots que vous vous attendez à trouver dans le passage que vous cherchez. Rien n'est écrit pour vous ici, il n'y a donc rien à attendre.",
        "pt": "Isto procura as palavras dentro dos livros, não os seus títulos. Escreva as palavras que espera encontrar na passagem que procura. Aqui nada é escrito por si, por isso não há nada a esperar.",
        "ar": "هذا يبحث في الكلمات داخل الكتب، لا في عناوينها. اكتب الكلمات التي تتوقع وجودها في المقطع الذي تبحث عنه. لا يُكتب لك شيء هنا، فليس هناك ما تنتظره.",
        "hi": "यह किताबों के भीतर के शब्द खोजता है, उनके शीर्षक नहीं। वे शब्द लिखिए जो आपको उस अंश में मिलने की उम्मीद है। यहाँ आपके लिए कुछ लिखा नहीं जाता, इसलिए इंतज़ार करने को कुछ नहीं है।",
        "bn": "এটি বইয়ের ভিতরের শব্দ খোঁজে, বইয়ের নাম নয়। আপনি যে অংশটি খুঁজছেন তাতে যে শব্দগুলি থাকবে বলে মনে করেন সেগুলি লিখুন। এখানে আপনার জন্য কিছু লেখা হয় না, তাই অপেক্ষা করারও কিছু নেই।",
        "zh": "这里搜索书里的字句，不是书名。写下你觉得会出现在那段文字里的词。这里不会替你写什么，所以也不用等。",
        "ru": "Здесь ищутся слова внутри книг, а не их названия. Напишите слова, которые вы ожидаете найти в нужном отрывке. Здесь за вас ничего не пишется, поэтому и ждать нечего.",
        "sw": "Hii hutafuta maneno yaliyomo ndani ya vitabu, si majina yao. Andika maneno unayotarajia kuyapata katika kifungu unachotafuta. Hapa hakuna kinachoandikwa kwa niaba yako, kwa hivyo hakuna cha kusubiri.",
        "id": "Ini mencari kata-kata di dalam buku, bukan judulnya. Tulis kata-kata yang Anda perkirakan ada di bagian yang Anda cari. Di sini tidak ada yang dituliskan untuk Anda, jadi tidak ada yang perlu ditunggu.",
        "ur": "یہ کتابوں کے اندر کے الفاظ تلاش کرتا ہے، ان کے نام نہیں۔ وہ الفاظ لکھیے جو آپ کے خیال میں اُس اقتباس میں ہوں گے۔ یہاں آپ کے لیے کچھ نہیں لکھا جاتا، اس لیے انتظار کرنے کو کچھ نہیں۔",
    },
    "search_by_name": {
        "en": "Looking for a book by name instead?",
        "es": "¿Buscas un libro por su nombre?",
        "fr": "Vous cherchez plutôt un livre par son nom ?",
        "pt": "Procura antes um livro pelo nome?",
        "ar": "تبحث عن كتاب باسمه بدلاً من ذلك؟",
        "hi": "क्या आप नाम से कोई किताब ढूँढ रहे हैं?",
        "bn": "নাম দিয়ে বই খুঁজছেন?",
        "zh": "想按书名找书？",
        "ru": "Ищете книгу по названию?",
        "sw": "Unatafuta kitabu kwa jina lake badala yake?",
        "id": "Mencari buku berdasarkan judulnya?",
        "ur": "کیا آپ نام سے کتاب ڈھونڈ رہے ہیں؟",
    },
    "search_catalogue": {
        "en": "The catalogue",
        "es": "El catálogo",
        "fr": "Le catalogue",
        "pt": "O catálogo",
        "ar": "الفهرس",
        "hi": "किताबों की सूची",
        "bn": "বইয়ের তালিকা",
        "zh": "书目",
        "ru": "Каталог",
        "sw": "Orodha ya vitabu",
        "id": "Katalog",
        "ur": "کتابوں کی فہرست",
    },
    "search_found": {
        "en": "Passages found: {0}",
        "es": "Pasajes encontrados: {0}",
        "fr": "Passages trouvés : {0}",
        "pt": "Passagens encontradas: {0}",
        "ar": "المقاطع الموجودة: {0}",
        "hi": "मिले अंश: {0}",
        "bn": "পাওয়া অংশ: {0}",
        "zh": "找到的段落：{0}",
        "ru": "Найдено отрывков: {0}",
        "sw": "Vifungu vilivyopatikana: {0}",
        "id": "Bagian yang ditemukan: {0}",
        "ur": "ملے ہوئے اقتباس: {0}",
    },
    "search_none": {
        "en": "No passage in the books on this hub has those words.",
        "es": "Ningún pasaje de los libros de este equipo tiene esas palabras.",
        "fr": "Aucun passage des livres de cet appareil ne contient ces mots.",
        "pt": "Nenhuma passagem dos livros deste equipamento tem essas palavras.",
        "ar": "لا يوجد في كتب هذا الجهاز مقطع يحتوي هذه الكلمات.",
        "hi": "इस डिवाइस की किताबों के किसी अंश में ये शब्द नहीं हैं।",
        "bn": "এই যন্ত্রের বইয়ের কোনও অংশে এই শব্দগুলি নেই।",
        "zh": "这台设备的书里没有一段有这些词。",
        "ru": "Ни в одном отрывке из книг на этом устройстве нет этих слов.",
        "sw": "Hakuna kifungu katika vitabu vya kifaa hiki chenye maneno hayo.",
        "id": "Tidak ada bagian di buku pada perangkat ini yang memuat kata-kata itu.",
        "ur": "اس آلے کی کتابوں کے کسی اقتباس میں یہ الفاظ نہیں ہیں۔",
    },
    "search_none_rest": {
        "en": "Try fewer words, or plainer ones: what is searched is the words the books themselves use.",
        "es": "Prueba con menos palabras, o más sencillas: lo que se busca son las palabras que usan los propios libros.",
        "fr": "Essayez moins de mots, ou des mots plus simples : ce qui est cherché, ce sont les mots qu'emploient les livres eux-mêmes.",
        "pt": "Tente menos palavras, ou mais simples: o que se procura são as palavras que os próprios livros usam.",
        "ar": "جرّب كلمات أقل، أو أبسط: ما يُبحث فيه هو الكلمات التي تستعملها الكتب نفسها.",
        "hi": "कम शब्द आज़माइए, या आसान शब्द: खोजा वही जाता है जो शब्द किताबें खुद इस्तेमाल करती हैं।",
        "bn": "কম শব্দ, বা সহজ শব্দ চেষ্টা করুন: যা খোঁজা হয় তা হল বইগুলি নিজে যে শব্দ ব্যবহার করে।",
        "zh": "少写几个词，或者换更平常的词：搜的是书上自己用的词。",
        "ru": "Попробуйте меньше слов или слова попроще: ищутся те слова, которые употребляют сами книги.",
        "sw": "Jaribu maneno machache, au rahisi zaidi: yanayotafutwa ni maneno ambayo vitabu vyenyewe hutumia.",
        "id": "Coba lebih sedikit kata, atau kata yang lebih biasa: yang dicari adalah kata-kata yang dipakai buku itu sendiri.",
        "ur": "کم الفاظ آزمائیے، یا زیادہ سادہ الفاظ: تلاش وہی الفاظ کیے جاتے ہیں جو کتابیں خود استعمال کرتی ہیں۔",
    },
    "searched_for": {
        "en": "Searched for {0}.",
        "es": "Se buscó {0}.",
        "fr": "Recherché : {0}.",
        "pt": "Procurou-se {0}.",
        "ar": "بُحث عن {0}.",
        "hi": "खोजा गया: {0}।",
        "bn": "খোঁজা হয়েছে: {0}।",
        "zh": "搜索了 {0}。",
        "ru": "Искали {0}.",
        "sw": "Ilitafutwa {0}.",
        "id": "Dicari: {0}.",
        "ur": "تلاش کیا گیا: {0}۔",
    },
    "set_aside": {
        "en": "Set aside as too common in the books here to narrow anything down: {0}.",
        "es": "Apartadas por ser demasiado frecuentes en estos libros para acotar nada: {0}.",
        "fr": "Mis de côté : trop fréquents dans ces livres pour restreindre quoi que ce soit : {0}.",
        "pt": "Postas de lado por serem demasiado comuns nestes livros para restringir alguma coisa: {0}.",
        "ar": "نُحّيت لأنها شائعة في هذه الكتب أكثر من أن تضيّق البحث: {0}.",
        "hi": "इन किताबों में इतने आम कि खोज सँकरी नहीं करते, इसलिए अलग रखे गए: {0}।",
        "bn": "এই বইগুলিতে এত সাধারণ যে খোঁজ সংকীর্ণ করে না, তাই সরিয়ে রাখা হয়েছে: {0}।",
        "zh": "在这些书里太常见，缩小不了范围，所以放到一边：{0}。",
        "ru": "Отложены как слишком частые в этих книгах, чтобы что-то сузить: {0}.",
        "sw": "Yaliwekwa kando kwa kuwa ni ya kawaida mno katika vitabu hivi kupunguza chochote: {0}.",
        "id": "Disisihkan karena terlalu umum di buku-buku ini untuk mempersempit apa pun: {0}.",
        "ur": "ان کتابوں میں اتنے عام کہ تلاش محدود نہیں کرتے، اس لیے الگ رکھے گئے: {0}۔",
    },
    "not_searched_for": {
        "en": "Not searched for: {0} — ordinary words that appear in almost every book, and so cannot tell one from another.",
        "es": "No se buscó: {0} — palabras corrientes que aparecen en casi todos los libros y no distinguen uno de otro.",
        "fr": "Non recherché : {0} — des mots courants présents dans presque tous les livres, qui ne distinguent donc rien.",
        "pt": "Não se procurou: {0} — palavras comuns que aparecem em quase todos os livros e não distinguem um do outro.",
        "ar": "لم يُبحث عن: {0} — كلمات عادية ترد في كل كتاب تقريباً، فلا تميّز كتاباً عن آخر.",
        "hi": "नहीं खोजा गया: {0} — आम शब्द, जो लगभग हर किताब में आते हैं और एक को दूसरे से अलग नहीं कर सकते।",
        "bn": "খোঁজা হয়নি: {0} — সাধারণ শব্দ, যা প্রায় প্রতিটি বইয়ে থাকে, তাই একটিকে অন্যটি থেকে আলাদা করতে পারে না।",
        "zh": "没有搜索：{0} — 几乎每本书里都有的普通词，分不出彼此。",
        "ru": "Не искали: {0} — обычные слова, которые встречаются почти в каждой книге и потому ничего не различают.",
        "sw": "Hayakutafutwa: {0} — maneno ya kawaida yanayotokea karibu kila kitabu, hivyo hayatofautishi kimoja na kingine.",
        "id": "Tidak dicari: {0} — kata biasa yang muncul di hampir setiap buku, jadi tidak membedakan satu dari yang lain.",
        "ur": "تلاش نہیں کیے گئے: {0} — عام الفاظ جو تقریباً ہر کتاب میں آتے ہیں، اس لیے ایک کو دوسرے سے الگ نہیں کر سکتے۔",
    },
    "all_have": {
        "en": "Every passage below has all of them.",
        "es": "Todos los pasajes de abajo las tienen todas.",
        "fr": "Tous les passages ci-dessous les contiennent tous.",
        "pt": "Todas as passagens abaixo têm todas elas.",
        "ar": "كل المقاطع أدناه تحتوي هذه الكلمات جميعاً.",
        "hi": "नीचे के हर अंश में ये सब हैं।",
        "bn": "নিচের প্রতিটি অংশে এগুলি সবই আছে।",
        "zh": "下面每一段都含有全部这些词。",
        "ru": "В каждом отрывке ниже есть все они.",
        "sw": "Kila kifungu hapa chini kina yote hayo.",
        "id": "Setiap bagian di bawah memuat semuanya.",
        "ur": "نیچے کے ہر اقتباس میں یہ سب موجود ہیں۔",
    },
    "with_all": {
        "en": "Passages with all of these words: {0}.",
        "es": "Pasajes con todas estas palabras: {0}.",
        "fr": "Passages contenant tous ces mots : {0}.",
        "pt": "Passagens com todas estas palavras: {0}.",
        "ar": "المقاطع التي تحتوي كل هذه الكلمات: {0}.",
        "hi": "इन सब शब्दों वाले अंश: {0}।",
        "bn": "এই সব শব্দ আছে এমন অংশ: {0}।",
        "zh": "含有全部这些词的段落：{0}。",
        "ru": "Отрывков со всеми этими словами: {0}.",
        "sw": "Vifungu vyenye maneno haya yote: {0}.",
        "id": "Bagian yang memuat semua kata ini: {0}.",
        "ur": "ان تمام الفاظ والے اقتباس: {0}۔",
    },
    "widened_any": {
        "en": "So this also shows passages with any one of them.",
        "es": "Por eso aquí también hay pasajes con solo una de ellas.",
        "fr": "Cette liste montre donc aussi des passages qui n'en contiennent qu'un seul.",
        "pt": "Por isso mostram-se também passagens com apenas uma delas.",
        "ar": "لذلك تُعرض هنا أيضاً مقاطع فيها كلمة واحدة منها.",
        "hi": "इसलिए यहाँ वे अंश भी दिखाए गए हैं जिनमें इनमें से कोई एक है।",
        "bn": "তাই এখানে এমন অংশও দেখানো হচ্ছে যেগুলিতে এর যেকোনো একটি আছে।",
        "zh": "所以下面也列出只含其中一个词的段落。",
        "ru": "Поэтому здесь показаны и отрывки, где есть хотя бы одно из них.",
        "sw": "Kwa hivyo hapa vinaonyeshwa pia vifungu vyenye lolote kati yao.",
        "id": "Karena itu di sini juga ditampilkan bagian yang memuat salah satunya.",
        "ur": "اس لیے یہاں وہ اقتباس بھی دکھائے جا رہے ہیں جن میں ان میں سے کوئی ایک ہے۔",
    },
    "widened_drop": {
        "en": "So {0} was given up, and these are the passages with the rest.",
        "es": "Por eso se dejó {0}, y estos son los pasajes con las demás.",
        "fr": "{0} a donc été abandonné, et voici les passages contenant le reste.",
        "pt": "Por isso {0} foi deixado de lado, e estas são as passagens com as restantes.",
        "ar": "لذلك تُرك {0}، وهذه هي المقاطع التي تحتوي البقية.",
        "hi": "इसलिए {0} छोड़ दिया गया, और ये बाकी शब्दों वाले अंश हैं।",
        "bn": "তাই {0} বাদ দেওয়া হয়েছে, আর এগুলি বাকি শব্দ থাকা অংশ।",
        "zh": "所以放弃了 {0}，下面是含有其余词的段落。",
        "ru": "Поэтому {0} было отброшено, и вот отрывки с остальными словами.",
        "sw": "Kwa hivyo {0} liliachwa, na hivi ndivyo vifungu vyenye maneno yaliyobaki.",
        "id": "Karena itu {0} dilepaskan, dan inilah bagian yang memuat sisanya.",
        "ur": "اس لیے {0} چھوڑ دیا گیا، اور یہ باقی الفاظ والے اقتباس ہیں۔",
    },
    "nothing_to_search": {
        "en": "There was nothing in that to search for.",
        "es": "En eso no había nada que buscar.",
        "fr": "Il n'y avait rien à chercher là-dedans.",
        "pt": "Ali não havia nada para procurar.",
        "ar": "لم يكن في ذلك ما يُبحث عنه.",
        "hi": "उसमें खोजने लायक कुछ नहीं था।",
        "bn": "তাতে খোঁজার মতো কিছু ছিল না।",
        "zh": "那里面没有可以搜索的词。",
        "ru": "В этом не было ничего, что можно искать.",
        "sw": "Hapakuwa na cha kutafuta katika hayo.",
        "id": "Tidak ada yang bisa dicari dari itu.",
        "ur": "اس میں تلاش کرنے کے لیے کچھ نہیں تھا۔",
    },
    "in_pack": {
        "en": "In {0}:",
        "es": "En {0}:",
        "fr": "Dans {0} :",
        "pt": "Em {0}:",
        "ar": "في {0}:",
        "hi": "{0} में:",
        "bn": "{0}-এ:",
        "zh": "在 {0} 里：",
        "ru": "В {0}:",
        "sw": "Katika {0}:",
        "id": "Di {0}:",
        "ur": "{0} میں:",
    },

    # -- Where a book came from, and what may be done with it -------------------------------
    #
    # `docs/CONTENT_PACKS.md` requires per-title provenance and licence to be visible for the
    # thing being read. These are the words that obligation is met in, so they are translated
    # with everything else: an obligation stated only in English is not met on an Urdu hub.
    "src_source": {
        "en": "Source", "es": "Origen", "fr": "Source", "pt": "Origem", "ar": "المصدر",
        "hi": "स्रोत", "bn": "উৎস", "zh": "来源", "ru": "Источник", "sw": "Chanzo",
        "id": "Sumber", "ur": "ماخذ",
    },
    "src_address": {
        "en": "Address", "es": "Dirección", "fr": "Adresse", "pt": "Endereço",
        "ar": "العنوان", "hi": "पता", "bn": "ঠিকানা", "zh": "网址", "ru": "Адрес",
        "sw": "Anwani", "id": "Alamat", "ur": "پتہ",
    },
    "src_edition": {
        "en": "Edition", "es": "Edición", "fr": "Édition", "pt": "Edição", "ar": "الإصدار",
        "hi": "संस्करण", "bn": "সংস্করণ", "zh": "版本", "ru": "Издание", "sw": "Toleo",
        "id": "Edisi", "ur": "ایڈیشن",
    },
    "src_copied": {
        "en": "Copied onto a hub",
        "es": "Copiado a un equipo",
        "fr": "Copié sur un appareil",
        "pt": "Copiado para um equipamento",
        "ar": "نُسخ إلى جهاز",
        "hi": "डिवाइस पर कॉपी किया गया",
        "bn": "যন্ত্রে কপি করা হয়েছে",
        "zh": "拷入设备的时间",
        "ru": "Скопировано на устройство",
        "sw": "Kilinakiliwa kwenye kifaa",
        "id": "Disalin ke perangkat",
        "ur": "آلے پر نقل کیا گیا",
    },
    "src_collection": {
        "en": "Collection", "es": "Colección", "fr": "Collection", "pt": "Coleção",
        "ar": "المجموعة", "hi": "संग्रह", "bn": "সংগ্রহ", "zh": "合集", "ru": "Подборка",
        "sw": "Mkusanyiko", "id": "Koleksi", "ur": "مجموعہ",
    },
    "licence": {
        "en": "Licence", "es": "Licencia", "fr": "Licence", "pt": "Licença",
        "ar": "الترخيص", "hi": "लाइसेंस", "bn": "লাইসেন্স", "zh": "许可", "ru": "Лицензия",
        "sw": "Leseni", "id": "Lisensi", "ur": "لائسنس",
    },
    "licence_terms": {
        "en": "Terms", "es": "Términos", "fr": "Conditions", "pt": "Termos",
        "ar": "الشروط", "hi": "शर्तें", "bn": "শর্তাবলি", "zh": "条款", "ru": "Условия",
        "sw": "Masharti", "id": "Ketentuan", "ur": "شرائط",
    },
    "licence_expression": {
        "en": "Recorded as", "es": "Registrado como", "fr": "Enregistré comme",
        "pt": "Registado como", "ar": "مسجَّل باسم", "hi": "इस रूप में दर्ज",
        "bn": "যেভাবে নথিভুক্ত", "zh": "记录为", "ru": "Записано как",
        "sw": "Imerekodiwa kama", "id": "Tercatat sebagai", "ur": "اس طور درج",
    },
    "licence_text": {
        "en": "Licence text", "es": "Texto de la licencia", "fr": "Texte de la licence",
        "pt": "Texto da licença", "ar": "نص الترخيص", "hi": "लाइसेंस का पाठ",
        "bn": "লাইসেন্সের পাঠ", "zh": "许可全文", "ru": "Текст лицензии",
        "sw": "Maandishi ya leseni", "id": "Teks lisensi", "ur": "لائسنس کا متن",
    },
    "licence_checked": {
        "en": "Last checked", "es": "Última comprobación", "fr": "Dernière vérification",
        "pt": "Última verificação", "ar": "آخر تحقق", "hi": "आख़िरी बार जाँचा",
        "bn": "শেষ যাচাই", "zh": "最后核对", "ru": "Последняя проверка",
        "sw": "Ilikaguliwa mwisho", "id": "Terakhir diperiksa", "ur": "آخری جانچ",
    },
    "licence_short": {
        "en": "Terms in short", "es": "Términos en resumen", "fr": "Conditions en bref",
        "pt": "Termos em resumo", "ar": "الشروط باختصار", "hi": "शर्तें संक्षेप में",
        "bn": "সংক্ষেপে শর্ত", "zh": "条款要点", "ru": "Условия кратко",
        "sw": "Masharti kwa kifupi", "id": "Ringkasan ketentuan", "ur": "شرائط مختصراً",
    },
    "licence_notes": {
        "en": "Notes", "es": "Notas", "fr": "Remarques", "pt": "Notas", "ar": "ملاحظات",
        "hi": "टिप्पणियाँ", "bn": "টীকা", "zh": "备注", "ru": "Примечания",
        "sw": "Maelezo", "id": "Catatan", "ur": "نوٹس",
    },
    "licence_unrecorded": {
        "en": "Licence not recorded",
        "es": "Licencia no registrada",
        "fr": "Licence non enregistrée",
        "pt": "Licença não registada",
        "ar": "الترخيص غير مسجَّل",
        "hi": "लाइसेंस दर्ज नहीं",
        "bn": "লাইসেন্স নথিভুক্ত নয়",
        "zh": "未记录许可",
        "ru": "Лицензия не записана",
        "sw": "Leseni haijarekodiwa",
        "id": "Lisensi tidak tercatat",
        "ur": "لائسنس درج نہیں",
    },
    "licence_field_of_use": {
        "en": "Restricted by field of use",
        "es": "Restringido por ámbito de uso",
        "fr": "Restreint par domaine d'utilisation",
        "pt": "Restrito por âmbito de uso",
        "ar": "مقيَّد بمجال الاستخدام",
        "hi": "उपयोग के क्षेत्र से सीमित",
        "bn": "ব্যবহারের ক্ষেত্র অনুসারে সীমিত",
        "zh": "按使用领域受限",
        "ru": "Ограничено областью применения",
        "sw": "Imezuiliwa kwa eneo la matumizi",
        "id": "Dibatasi menurut bidang penggunaan",
        "ur": "استعمال کے میدان سے محدود",
    },
    "licence_account": {
        "en": "Required an account or agreement to obtain",
        "es": "Requirió una cuenta o un acuerdo para obtenerlo",
        "fr": "A exigé un compte ou un accord pour être obtenu",
        "pt": "Exigiu uma conta ou um acordo para ser obtido",
        "ar": "تطلَّب حسابًا أو موافقة للحصول عليه",
        "hi": "पाने के लिए खाता या सहमति चाहिए थी",
        "bn": "পেতে অ্যাকাউন্ট বা সম্মতি লেগেছিল",
        "zh": "取得时需要账号或同意条款",
        "ru": "Для получения требовался аккаунт или согласие",
        "sw": "Kilihitaji akaunti au makubaliano ili kupatikana",
        "id": "Perlu akun atau persetujuan untuk memperolehnya",
        "ur": "حاصل کرنے کے لیے اکاؤنٹ یا رضامندی درکار تھی",
    },
    "licence_copyable": {
        "en": "May be copied to another hub",
        "es": "Puede copiarse a otro equipo",
        "fr": "Peut être copié sur un autre appareil",
        "pt": "Pode ser copiado para outro equipamento",
        "ar": "يجوز نسخه إلى جهاز آخر",
        "hi": "दूसरे डिवाइस पर कॉपी किया जा सकता है",
        "bn": "অন্য যন্ত্রে কপি করা যাবে",
        "zh": "可以拷到另一台设备",
        "ru": "Можно скопировать на другое устройство",
        "sw": "Kinaweza kunakiliwa kwenye kifaa kingine",
        "id": "Boleh disalin ke perangkat lain",
        "ur": "دوسرے آلے پر نقل کیا جا سکتا ہے",
    },

    # -- An address the hub does not serve --------------------------------------------------
    "not_found": {
        "en": "Nothing at that address",
        "es": "No hay nada en esa dirección",
        "fr": "Rien à cette adresse",
        "pt": "Não há nada nesse endereço",
        "ar": "لا شيء على هذا العنوان",
        "hi": "उस पते पर कुछ नहीं है",
        "bn": "সেই ঠিকানায় কিছু নেই",
        "zh": "这个地址上没有东西",
        "ru": "По этому адресу ничего нет",
        "sw": "Hakuna kitu kwenye anwani hiyo",
        "id": "Tidak ada apa pun di alamat itu",
        "ur": "اس پتے پر کچھ نہیں ہے",
    },
    "not_found_lede": {
        "en": "This hub does not have a page there. Everything it does have starts from the front page.",
        "es": "Este equipo no tiene ninguna página ahí. Todo lo que sí tiene empieza en la página de inicio.",
        "fr": "Cet appareil n'a pas de page à cet endroit. Tout ce qu'il a commence à la page d'accueil.",
        "pt": "Este equipamento não tem nenhuma página aí. Tudo o que tem começa na página inicial.",
        "ar": "لا توجد صفحة هناك على هذا الجهاز. كل ما لديه يبدأ من الصفحة الأولى.",
        "hi": "इस डिवाइस पर वहाँ कोई पन्ना नहीं है। जो कुछ है वह सब पहले पन्ने से शुरू होता है।",
        "bn": "এই যন্ত্রে সেখানে কোনও পাতা নেই। যা কিছু আছে সবই প্রথম পাতা থেকে শুরু।",
        "zh": "这台设备在那里没有页面。它有的一切都从首页开始。",
        "ru": "На этом устройстве там нет страницы. Всё, что есть, начинается с первой страницы.",
        "sw": "Kifaa hiki hakina ukurasa hapo. Kila kilichopo huanzia ukurasa wa mbele.",
        "id": "Perangkat ini tidak punya halaman di sana. Semua yang ada dimulai dari halaman depan.",
        "ur": "اس آلے پر وہاں کوئی صفحہ نہیں ہے۔ جو کچھ ہے وہ سب پہلے صفحے سے شروع ہوتا ہے۔",
    },
    "go_home": {
        "en": "Go to {0}",
        "es": "Ir a {0}",
        "fr": "Aller à {0}",
        "pt": "Ir para {0}",
        "ar": "اذهب إلى {0}",
        "hi": "{0} पर जाएँ",
        "bn": "{0}-এ যান",
        "zh": "前往 {0}",
        "ru": "Перейти к {0}",
        "sw": "Nenda kwa {0}",
        "id": "Buka {0}",
        "ur": "{0} پر جائیں",
    },
    # -- Files people add from their own phones. Added 7 December 2026; like every other
    # -- translation here, none of these has been read by a speaker.
    "files": {
        "en": "Files",
        "es": "Archivos",
        "fr": "Fichiers",
        "pt": "Ficheiros",
        "ar": "الملفات",
        "hi": "फ़ाइलें",
        "bn": "ফাইল",
        "zh": "文件",
        "ru": "Файлы",
        "sw": "Faili",
        "id": "Berkas",
        "ur": "فائلیں",
    },
    "files_add": {
        "en": "Add a file",
        "es": "Añadir un archivo",
        "fr": "Ajouter un fichier",
        "pt": "Adicionar um ficheiro",
        "ar": "أضف ملفًا",
        "hi": "फ़ाइल जोड़ें",
        "bn": "ফাইল যোগ করুন",
        "zh": "添加文件",
        "ru": "Добавить файл",
        "sw": "Ongeza faili",
        "id": "Tambah berkas",
        "ur": "فائل شامل کریں",
    },
    "files_notice": {
        "en": "Everyone who uses this hub can see the files added here.",
        "es": "Todas las personas que usan este equipo pueden ver los archivos añadidos aquí.",
        "fr": "Toutes les personnes qui utilisent cet appareil peuvent voir les fichiers ajoutés ici.",
        "pt": "Todas as pessoas que usam este equipamento podem ver os ficheiros adicionados aqui.",
        "ar": "كل من يستخدم هذا الجهاز يمكنه رؤية الملفات المضافة هنا.",
        "hi": "इस डिवाइस का उपयोग करने वाला हर व्यक्ति यहाँ जोड़ी गई फ़ाइलें देख सकता है।",
        "bn": "এই যন্ত্র ব্যবহারকারী সবাই এখানে যোগ করা ফাইল দেখতে পারে।",
        "zh": "使用这台设备的每个人都能看到这里添加的文件。",
        "ru": "Все, кто пользуется этим устройством, видят добавленные сюда файлы.",
        "sw": "Kila mtu anayetumia kifaa hiki anaweza kuona faili zilizoongezwa hapa.",
        "id": "Semua orang yang memakai perangkat ini dapat melihat berkas yang ditambahkan di sini.",
        "ur": "اس آلے کو استعمال کرنے والا ہر شخص یہاں شامل کی گئی فائلیں دیکھ سکتا ہے۔",
    },
    "files_none": {
        "en": "No files yet.",
        "es": "Aún no hay archivos.",
        "fr": "Aucun fichier pour l'instant.",
        "pt": "Ainda não há ficheiros.",
        "ar": "لا توجد ملفات بعد.",
        "hi": "अभी कोई फ़ाइल नहीं है।",
        "bn": "এখনও কোনো ফাইল নেই।",
        "zh": "还没有文件。",
        "ru": "Файлов пока нет.",
        "sw": "Bado hakuna faili.",
        "id": "Belum ada berkas.",
        "ur": "ابھی کوئی فائل نہیں ہے۔",
    },
    "files_refused": {
        "en": "This file could not be added. It may be too big, or a kind this hub does not keep.",
        "es": "No se pudo añadir este archivo. Puede ser demasiado grande o de un tipo que este equipo no guarda.",
        "fr": "Ce fichier n'a pas pu être ajouté. Il est peut-être trop gros, ou d'un type que cet appareil ne garde pas.",
        "pt": "Não foi possível adicionar este ficheiro. Pode ser demasiado grande ou de um tipo que este equipamento não guarda.",
        "ar": "تعذرت إضافة هذا الملف. قد يكون كبيرًا جدًا أو من نوع لا يحفظه هذا الجهاز.",
        "hi": "यह फ़ाइल जोड़ी नहीं जा सकी। यह बहुत बड़ी हो सकती है, या ऐसी किस्म की जिसे यह डिवाइस नहीं रखता।",
        "bn": "এই ফাইল যোগ করা যায়নি। এটি খুব বড় হতে পারে, অথবা এমন ধরনের যা এই যন্ত্র রাখে না।",
        "zh": "无法添加这个文件。它可能太大，或者是这台设备不保存的类型。",
        "ru": "Этот файл не удалось добавить. Возможно, он слишком большой или такого типа, который это устройство не хранит.",
        "sw": "Faili hii haikuweza kuongezwa. Huenda ni kubwa mno, au ni aina ambayo kifaa hiki hakihifadhi.",
        "id": "Berkas ini tidak dapat ditambahkan. Mungkin terlalu besar, atau jenisnya tidak disimpan perangkat ini.",
        "ur": "یہ فائل شامل نہیں ہو سکی۔ ہو سکتا ہے یہ بہت بڑی ہو، یا ایسی قسم کی ہو جو یہ آلہ نہیں رکھتا۔",
    },
    # -- Talking to the hub. Added 7 December 2026; not read by a speaker either.
    "talk": {
        "en": "Tap and talk",
        "es": "Toca y habla",
        "fr": "Touchez et parlez",
        "pt": "Toque e fale",
        "ar": "اضغط وتكلّم",
        "hi": "दबाएँ और बोलें",
        "bn": "চাপুন এবং বলুন",
        "zh": "点一下，然后说话",
        "ru": "Нажмите и говорите",
        "sw": "Bonyeza na uongee",
        "id": "Ketuk dan bicara",
        "ur": "دبائیں اور بولیں",
    },
    "unheard": {
        "en": "That could not be heard. Try again, or type your question.",
        "es": "No se pudo oír. Inténtalo de nuevo o escribe tu pregunta.",
        "fr": "Cela n'a pas pu être entendu. Réessayez, ou écrivez votre question.",
        "pt": "Não foi possível ouvir. Tente de novo, ou escreva a sua pergunta.",
        "ar": "تعذّر سماع ذلك. حاول مرة أخرى أو اكتب سؤالك.",
        "hi": "यह सुना नहीं जा सका। फिर कोशिश करें, या अपना सवाल लिखें।",
        "bn": "এটি শোনা যায়নি। আবার চেষ্টা করুন, অথবা আপনার প্রশ্ন লিখুন।",
        "zh": "没有听清。请再试一次，或者把问题写下来。",
        "ru": "Не удалось расслышать. Попробуйте ещё раз или напишите вопрос.",
        "sw": "Haikusikika. Jaribu tena, au andika swali lako.",
        "id": "Tidak terdengar. Coba lagi, atau ketik pertanyaan Anda.",
        "ur": "یہ سنا نہیں جا سکا۔ دوبارہ کوشش کریں، یا اپنا سوال لکھیں۔",
    },
}


def _by_language(strings):
    """`STRINGS` turned inside out, because `Words` reads one language at a time.

    The table above is written key-major so a person can review a sentence in twelve languages
    at once. A page renders in one language and wants all its strings together. This is the one
    place those two shapes meet, and it happens once at import.

    A language missing from a row simply does not get that key, which is exactly what
    `Words.__getitem__` already falls back to English on -- so a row somebody has not finished
    translating costs a reader one English sentence rather than a blank button.
    """
    table = {language["code"]: {} for language in LANGUAGES}
    for name, per_language in strings.items():
        for code, value in per_language.items():
            table[code][name] = value
    return table


#: The same strings, one dictionary per language. Built from both tables, never edited directly.
#:
#: `STRINGS` is key-major and complete for twelve languages. `CORE` is language-major and holds
#: the words a reader touches for many more. A language in the second gets its own words for
#: everything it carries and English for the rest, which is what `Words.__getitem__` has always
#: done for a missing string.
WORDS = _by_language(STRINGS)
for _code, _core in CORE.items():
    WORDS.setdefault(_code, {}).update(_core)
for _code, _said in MESSAGE_TEXT.items():
    if len(_said) != len(MESSAGE_KEYS):
        raise ValueError("message_strings: {0} has {1} strings".format(_code, len(_said)))
    WORDS[_code].update(zip(MESSAGE_KEYS, _said))


def language(code):
    """The language record for a code, falling back to English.

    Anything not in the table is English rather than an error. A `lang` in the query string is
    whatever arrived over the network -- a typo, a stale bookmark, something hostile -- and the
    only sane answer to all three is the page a reader would have got without it.
    """
    return LANGUAGE_BY_CODE.get((code or "").strip().lower(), LANGUAGE_BY_CODE[DEFAULT_LANGUAGE])


class Words:
    """The interface's words in one language, with English behind them."""

    def __init__(self, code, keep_in_links=False):
        # `keep_in_links` is for a reader whose phone asks for one language and who picked
        # another: the pick has to ride on every link, even when the pick is English.
        self.keep_in_links = keep_in_links
        self.language = language(code)
        self.code = self.language["code"]
        self.dir = self.language["dir"]
        self._words = WORDS.get(self.code, WORDS[DEFAULT_LANGUAGE])

    def __getitem__(self, name):
        # English rather than a KeyError: a missing string is a translation that is not finished
        # yet, and an unfinished translation should cost a reader one English word rather than
        # the whole page.
        fallback = WORDS[DEFAULT_LANGUAGE][name]
        return self._words.get(name, fallback)

    @property
    def answers(self):
        """Whether this hub's model has been measured to write usable prose in this language.

        The interface is offered in far more languages than the model writes well in, and the
        page says which it is looking at rather than implying the two are the same.
        """
        return self.language.get("answers", ANSWERS_UNTESTED)

    @property
    def is_default(self):
        return self.code == DEFAULT_LANGUAGE

    @property
    def carried(self):
        """Whether links and forms have to name this language to keep the reader in it."""
        return self.keep_in_links or not self.is_default

    def link(self, href):
        """`href` with this language carried into it.

        Every internal link on a translated page goes through here, because the choice lives in
        the URL and a link that dropped it would put the reader back in English one tap after
        they left it. English adds nothing, so an English hub's addresses are exactly what they
        were before this existed.
        """
        if not self.carried:
            return href
        separator = "&amp;" if "?" in href else "?"
        return "{0}{1}lang={2}".format(href, separator, quote(self.code, safe=""))


def from_accept_language(header):
    """The first language a browser's `Accept-Language` asks for that this hub offers.

    Returns a code, or `None` when the header is missing or names nothing on offer. Regions
    are dropped (`pt-BR` is `pt`) and `*` is ignored.
    """
    wanted = []
    for position, part in enumerate((header or "").split(",")):
        tag, _, params = part.strip().partition(";")
        weight = 1.0
        for param in params.split(";"):
            name, _, value = param.strip().partition("=")
            if name == "q":
                try:
                    weight = float(value)
                except ValueError:
                    weight = 0.0
        code = tag.strip().lower().split("-")[0]
        # Phones send `fil` for Filipino, and old Androids `in` and `iw`.
        code = {"fil": "tl", "in": "id", "iw": "he"}.get(code, code)
        if code in LANGUAGE_BY_CODE and weight > 0:
            wanted.append((-weight, position, code))
    return min(wanted)[2] if wanted else None


def _script(text):
    """The script most of a text's letters are in, as Unicode names it (`LATIN`, `THAI`...)."""
    scripts = Counter(
        unicodedata.name(letter, "?").split()[0] for letter in text or "" if letter.isalpha()
    )
    if scripts["HIRAGANA"] or scripts["KATAKANA"]:
        return "KANA"
    return scripts.most_common(1)[0][0] if scripts else None


#: Scripts only one offered language is written in, worked out from the language table.
_BY_SCRIPT = {}
for _language in LANGUAGES:
    _BY_SCRIPT.setdefault(_script(_language["endonym"]), []).append(_language["code"])
ONLY_LANGUAGE_OF_SCRIPT = {
    script: codes[0] for script, codes in _BY_SCRIPT.items() if len(codes) == 1
}
if "ja" in LANGUAGE_BY_CODE:
    ONLY_LANGUAGE_OF_SCRIPT["KANA"] = "ja"


def from_typed_text(text):
    """The language a typed question is in, when its script settles it; otherwise `None`.

    Script only: Thai letters mean Thai, but Latin letters could be thirty languages and
    Arabic letters four, so those return `None` and the reader's own choice stands.
    """
    return ONLY_LANGUAGE_OF_SCRIPT.get(_script(text))

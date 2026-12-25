"""The finished flagship story, `dadi-aaina`, in Hinglish, English and Hindi.

One shared shot list (visuals, camera, mood, sound) and one set of lines per
language, so every variant cuts on the same beats.
"""

from __future__ import annotations

import copy

from .topics import FICTION_LABEL

_BLUEPRINT = [
    # (id, beat, visual, camera, mood, sfx, overlays, [speaker slots])
    ("s01", "hook", {"preset": "mirror_covered"}, "slow_push", "diya_warm", ["drone"], [],
     ["NARRATOR"]),
    ("s02", "setup", {"preset": "room_characters", "characters": [
        {"who": "maa", "expression": "stern", "hold_diya": True},
        {"who": "chintu", "expression": "worried", "gaze": [-0.7, -0.7]}]},
     "static", "diya_warm", ["drone"], [], ["MAA"]),
    ("s03", "escalation", {"preset": "mirror_covered", "knock": 3, "viewer": "chintu"},
     "shake", "dark_dread", ["drone", "heartbeat", "knock@after_line"], [], ["NARRATOR"]),
    ("s04", "escalation", {"preset": "closeup", "who": "chintu", "expression": "scared"},
     "zoom_in", "mirror_cold", ["drone", "heartbeat"], [], ["MIRROR_DADI"]),
    ("s05", "escalation", {"preset": "hands_lift_cloth", "who": "dadi",
                           "expression": "crying"},
     "zoom_in", "diya_warm", ["drone", "heartbeat", "creak"], [], ["NARRATOR"]),
    ("s06", "twist_1", {"preset": "mirror_reflection", "viewer": "chintu", "reflection": {
        "kind": "character", "who": "dadi", "expression": "crying", "hands_on_glass": True}},
     "slow_push", "mirror_cold", ["drone", "heavy_hit"], [], ["NARRATOR"]),
    ("s07", "twist_1", {"preset": "sleeping_cot", "who": "dadi",
                        "expression": "asleep_smile"},
     "pan_left", "dark_dread", ["drone", "heartbeat"], [], ["NARRATOR"]),
    ("s08", "escalation", {"preset": "mirror_reflection", "reflection": {
        "kind": "character", "who": "dadi", "expression": "scared", "hands_on_glass": True}},
     "zoom_in", "mirror_cold", ["drone", "heartbeat"], [], ["MIRROR_DADI"]),
    ("s09", "escalation", {"preset": "fog_glass", "who": "dadi", "text": "{fog}"},
     "slow_push", "mirror_cold", ["drone", "heartbeat", "breath_fog"], ["fog"],
     ["NARRATOR"]),
    ("s10", "twist_2", {"preset": "doorway", "who": "maa", "expression": "blank",
                        "hold_diya": True},
     "zoom_in", "dark_dread", ["drone", "heartbeat", "creak"], [], ["CHINTU", "NARRATOR"]),
    ("s11", "twist_2", {"preset": "mirror_reflection", "viewer": "chintu",
                        "reflection": {"kind": "empty_door", "floating_diya": True}},
     "zoom_in", "mirror_cold", ["drone", "heartbeat"], [], ["NARRATOR"]),
    ("s12", "twist_2", {"preset": "closeup", "who": "maa", "expression": "grin",
                        "glow_eyes": True},
     "zoom_in", "reveal_flash", ["drone", "heavy_hit"], ["shake"], ["MAA"]),
    ("s13", "outro", {"preset": "mirror_covered", "handprints": 2, "knock": 2},
     "slow_push", "dark_dread", ["drone", "knock@after_line"], [], ["NARRATOR"]),
    ("s14", "sting", {"preset": "end_card", "cta": "{cta}"}, "slow_push", "dark_dread",
     ["heavy_hit"], [], []),
]

_VOICE_FX = {4: "behind_glass", 8: "behind_glass"}
_PAUSES = {3: 1.5, 6: 0.7, 9: 0.8, 13: 0.9, 14: 1.6}

_CAST = {"MAA": {"look": "maa", "voice": "female_low"},
         "DADI": {"look": "dadi", "voice": "elder_female"},
         "MIRROR_DADI": {"look": "dadi", "voice": "elder_female"},
         "CHINTU": {"look": "chintu", "voice": "child"}}

_THUMB = {
    "left": {"visual": {"preset": "closeup", "who": "chintu", "expression": "scared"},
             "mood": "diya_warm"},
    "right": {"visual": {"preset": "mirror_reflection", "reflection": {
        "kind": "character", "who": "dadi", "expression": "crying",
        "hands_on_glass": True}}, "mood": "mirror_cold"},
}

_VARIANTS = {
    "hinglish": {
        "title": "Dadi Aur Laal Kapde Wala Aaina",
        "thumbnail_text": "AAINE MEIN DADI | *RO RAHI THI!*",
        "fog": "BHAAG", "cta": "PART 2 KE LIYE FOLLOW KAREIN",
        "lines": [
            ("Hamare ghar mein ek hi aaina tha. Aur us par hamesha... laal kapda pada "
             "rehta tha.", "GHAR MEIN EK HI *AAINA* | US PAR HAMESHA... | *LAAL KAPDA*"),
            ("Chintu, yeh kapda kabhi mat hatana. Dadi ko apni shakal se dar lagta hai.",
             "YEH KAPDA | KABHI *MAT HATANA* | DADI KO APNI SHAKAL SE | *DAR* LAGTA HAI"),
            ("Par us raat... aaine ke andar se kisi ne teen baar khatkhataya.",
             "PAR US RAAT... | AAINE KE *ANDAR* SE | TEEN BAAR *KHATKHATAYA*"),
            ("Chintu... beta... kapda hata de.", "CHINTU... BETA... | *KAPDA HATA DE*"),
            ("Chintu ne kaanpte haathon se kapda uthaya.",
             "KAANPTE *HAATHON* SE | KAPDA *UTHAYA*"),
            ("Aaine mein Dadi thi. Ro rahi thi.", "AAINE MEIN *DADI* THI | *RO RAHI THI*"),
            ("Lekin Dadi toh... uske peeche so rahi thi.",
             "LEKIN DADI TOH... | *PEECHE* SO RAHI THI"),
            ("Jo bahar hai, woh teri Dadi nahi hai. Main saat saal se yahan band hoon.",
             "JO *BAHAR* HAI | WOH TERI DADI *NAHI* HAI | SAAT SAAL SE | YAHAN *BAND* HOON"),
            ("Sheeshe par andar se bhaap jami. Aur ek ungli ne likha... bhaag.",
             "SHEESHE PAR *BHAAP* JAMI | UNGLI NE LIKHA... | *BHAAG!*"),
            ("Maa! Maa!", "*MAA! MAA!*"),
            ("Maa darwaze par khadi thi.", "MAA *DARWAZE* PAR KHADI THI"),
            ("Par aaine mein... darwaza khaali tha.",
             "PAR AAINE MEIN... | DARWAZA *KHAALI* THA"),
            ("Maine mana kiya tha na, beta.", "MAINE *MANA* KIYA THA NA"),
            ("Aaj bhi us aaine par laal kapda hai. Bas ab andar se... do log khatkhatate "
             "hain.", "AAJ BHI US AAINE PAR | *LAAL KAPDA* HAI | AB ANDAR SE... | *DO LOG* "
             "KHATKHATATE HAIN"),
        ],
        "upload": {
            "titles": [
                "Dadi Aur Laal Kapde Wala Aaina | Horror Story in Hindi",
                "Aaine Se Kapda Mat Hatana... Andar Dadi Ro Rahi Thi",
                "Maa Ne Aaina Kyun Dhaka Tha? | Gaon Ki Darawni Kahani",
            ],
            "description": (
                "Ghar ka ek hi aaina, aur us par hamesha laal kapda. Chintu ko bas ek baat "
                "mana thi: kapda kabhi mat hatana.\n\n"
                "Us raat aaine ke andar se kisi ne teen baar khatkhataya.\n\n"
                "Yeh ek kalpanik kahani hai (original fiction), manoranjan ke liye. End tak "
                "dekhiye, aakhri line sab badal deti hai."),
            "hashtags": ["#horrorstory", "#hindihorror", "#darawnikahani", "#gaonkikahani",
                         "#animatedhorror", "#bhootkikahani", "#horrorshorts", "#shorts",
                         "#reels", "#kahani"],
            "pinned_comment": "Aapke hisaab se aaine ke andar doosra kaun hai? Comment mein "
                              "batao. Part 2 chahiye toh follow kar lo.",
        },
    },
    "english": {
        "title": "The Mirror Under the Red Cloth",
        "thumbnail_text": "GRANDMA WAS *CRYING* | IN THE MIRROR",
        "fog": "RUN", "cta": "FOLLOW FOR PART 2",
        "lines": [
            ("There was only one mirror in our house. And it was always covered... with a "
             "red cloth.", "ONLY ONE *MIRROR* | ALWAYS COVERED... | WITH A *RED CLOTH*"),
            ("Chintu, never lift this cloth. Grandma is afraid of her own face.",
             "*NEVER* LIFT THIS CLOTH | GRANDMA FEARS | HER *OWN FACE*"),
            ("But that night... something knocked three times, from inside the mirror.",
             "BUT THAT NIGHT... | *THREE KNOCKS* | FROM *INSIDE* THE MIRROR"),
            ("Chintu... my child... lift the cloth.", "CHINTU... MY CHILD... | *LIFT THE "
             "CLOTH*"),
            ("With shaking hands, Chintu lifted it.", "WITH *SHAKING* HANDS | HE LIFTED IT"),
            ("Grandma was in the mirror. She was crying.",
             "*GRANDMA* WAS IN THE MIRROR | SHE WAS *CRYING*"),
            ("But Grandma... was asleep right behind him.",
             "BUT GRANDMA... | WAS ASLEEP *BEHIND HIM*"),
            ("The one out there is not your grandma. I have been locked in here for seven "
             "years.", "THE ONE *OUT THERE* | IS *NOT* YOUR GRANDMA | LOCKED IN HERE | FOR "
             "*SEVEN YEARS*"),
            ("The glass fogged up from the inside. And a finger wrote one word... run.",
             "THE GLASS *FOGGED* UP | A FINGER WROTE... | *RUN!*"),
            ("Maa! Maa!", "*MAA! MAA!*"),
            ("His mother was standing in the doorway.", "MOTHER STOOD | IN THE *DOORWAY*"),
            ("But in the mirror... the doorway was empty.",
             "BUT IN THE MIRROR... | THE DOORWAY WAS *EMPTY*"),
            ("I told you not to, my child.", "I *TOLD YOU* NOT TO"),
            ("That mirror is still under a red cloth. Only now... two of them knock from "
             "inside.", "STILL UNDER | A *RED CLOTH* | ONLY NOW... | *TWO* KNOCK FROM INSIDE"),
        ],
        "upload": {
            "titles": [
                "The Mirror Under the Red Cloth | Animated Horror Story",
                "Never Lift the Cloth. Grandma Was Crying Inside the Mirror",
                "Why Did Mother Cover the Only Mirror? | Village Horror Short",
            ],
            "description": (
                "One mirror in the house, always under a red cloth. Chintu had one rule: "
                "never lift it.\n\n"
                "That night, something knocked three times from inside the glass.\n\n"
                "This is an original work of fiction, made for entertainment. Watch to the "
                "end: the last line changes everything."),
            "hashtags": ["#horrorstory", "#animatedhorror", "#scarystories", "#folkhorror",
                         "#indianhorror", "#horrorshorts", "#creepy", "#shorts", "#reels",
                         "#storytime"],
            "pinned_comment": "Who do you think the second one inside the mirror is? Tell "
                              "me below, and follow for part 2.",
        },
    },
    "hindi": {
        "title": "दादी और लाल कपड़े वाला आईना",
        "thumbnail_text": "आईने में दादी | *रो रही थी!*",
        "fog": "भाग", "cta": "पार्ट 2 के लिए फ़ॉलो करें",
        "lines": [
            ("हमारे घर में एक ही आईना था। और उस पर हमेशा... लाल कपड़ा पड़ा रहता था।",
             "घर में एक ही *आईना* | उस पर हमेशा... | *लाल कपड़ा*"),
            ("चिंटू, यह कपड़ा कभी मत हटाना। दादी को अपनी शक्ल से डर लगता है।",
             "यह कपड़ा | कभी *मत हटाना* | दादी को अपनी शक्ल से | *डर* लगता है"),
            ("पर उस रात... आईने के अंदर से किसी ने तीन बार खटखटाया।",
             "पर उस रात... | आईने के *अंदर* से | तीन बार *खटखटाया*"),
            ("चिंटू... बेटा... कपड़ा हटा दे।", "चिंटू... बेटा... | *कपड़ा हटा दे*"),
            ("चिंटू ने काँपते हाथों से कपड़ा उठाया।", "काँपते *हाथों* से | कपड़ा *उठाया*"),
            ("आईने में दादी थी। रो रही थी।", "आईने में *दादी* थी | *रो रही थी*"),
            ("लेकिन दादी तो... उसके पीछे सो रही थी।", "लेकिन दादी तो... | *पीछे* सो रही थी"),
            ("जो बाहर है, वह तेरी दादी नहीं है। मैं सात साल से यहाँ बंद हूँ।",
             "जो *बाहर* है | वह तेरी दादी *नहीं* है | सात साल से | यहाँ *बंद* हूँ"),
            ("शीशे पर अंदर से भाप जमी। और एक उँगली ने लिखा... भाग।",
             "शीशे पर *भाप* जमी | उँगली ने लिखा... | *भाग!*"),
            ("माँ! माँ!", "*माँ! माँ!*"),
            ("माँ दरवाज़े पर खड़ी थी।", "माँ *दरवाज़े* पर खड़ी थी"),
            ("पर आईने में... दरवाज़ा ख़ाली था।", "पर आईने में... | दरवाज़ा *ख़ाली* था"),
            ("मैंने मना किया था ना, बेटा।", "मैंने *मना* किया था ना"),
            ("आज भी उस आईने पर लाल कपड़ा है। बस अब अंदर से... दो लोग खटखटाते हैं।",
             "आज भी उस आईने पर | *लाल कपड़ा* है | अब अंदर से... | *दो लोग* खटखटाते हैं"),
        ],
        "upload": {
            "titles": [
                "दादी और लाल कपड़े वाला आईना | डरावनी कहानी",
                "आईने से कपड़ा मत हटाना... अंदर दादी रो रही थी",
                "माँ ने आईना क्यों ढका था? | गाँव की डरावनी कहानी",
            ],
            "description": (
                "घर का एक ही आईना, और उस पर हमेशा लाल कपड़ा। चिंटू को बस एक बात मना थी: "
                "कपड़ा कभी मत हटाना।\n\n"
                "उस रात आईने के अंदर से किसी ने तीन बार खटखटाया।\n\n"
                "यह एक काल्पनिक कहानी है (original fiction), सिर्फ़ मनोरंजन के लिए। अंत तक "
                "देखिए, आख़िरी लाइन सब बदल देती है।"),
            "hashtags": ["#horrorstory", "#hindihorror", "#डरावनीकहानी", "#गाँवकीकहानी",
                         "#animatedhorror", "#भूतकीकहानी", "#horrorshorts", "#shorts",
                         "#reels", "#कहानी"],
            "pinned_comment": "आपके हिसाब से आईने के अंदर दूसरा कौन है? कमेंट में बताइए। "
                              "पार्ट 2 चाहिए तो फ़ॉलो कर लीजिए।",
        },
    },
}


def _fill(value, mapping: dict):
    if isinstance(value, str):
        for key, replacement in mapping.items():
            value = value.replace("{" + key + "}", replacement)
        return value
    if isinstance(value, dict):
        return {k: _fill(v, mapping) for k, v in value.items()}
    if isinstance(value, list):
        return [_fill(v, mapping) for v in value]
    return value


def flagship(topic_id: str, language: str) -> dict | None:
    """The finished `dadi-aaina` story in the given language, else None."""
    if topic_id != "dadi-aaina" or language not in _VARIANTS:
        return None
    from .script import SCHEMA, make_line
    variant = _VARIANTS[language]
    mapping = {"fog": variant["fog"], "cta": variant["cta"]}
    scenes = []
    n = 0
    for sid, beat, visual, camera, mood, cues, overlays, speakers in _BLUEPRINT:
        lines = []
        for speaker in speakers:
            text, caption = variant["lines"][n]
            n += 1
            lines.append(make_line(speaker, text, caption, voice_fx=_VOICE_FX.get(n),
                                   pause_after=_PAUSES.get(n)))
        scene = {"id": sid, "beat": beat, "visual": _fill(copy.deepcopy(visual), mapping),
                 "camera": camera, "mood": mood, "sfx": list(cues),
                 "overlays": list(overlays), "lines": lines}
        if not lines:
            scene["hold_s"] = 2.4
        scenes.append(scene)
    return {
        "schema": SCHEMA, "id": "dadi-aaina", "title": variant["title"],
        "language": language, "style": "indian_village", "fiction_label": FICTION_LABEL,
        "thumbnail_text": variant["thumbnail_text"], "target_duration_s": 60,
        "characters": copy.deepcopy(_CAST), "scenes": scenes,
        "thumbnail": copy.deepcopy(_THUMB), "upload": copy.deepcopy(variant["upload"]),
    }


def flagship_languages() -> tuple[str, ...]:
    return tuple(_VARIANTS)

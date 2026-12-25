"""Curated catalog of original double-twist horror short concepts.

Every topic is original fiction written for this project. Each entry carries a
draft beat sheet in its native language so `init-story` can scaffold a
renderable first pass for any topic; the flagship `dadi-aaina` ships as a
finished script in `stories.py`.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field

STYLES = {
    "indian_village": "Indian village horror (Hinglish/Hindi folklore)",
    "western_documentary": "Western documentary horror (English, case-file tone)",
}

FICTION_LABEL = "Original fiction"


@dataclass(frozen=True)
class Topic:
    id: str
    title: str
    style: str
    language: str
    thumbnail_text: str
    logline: str
    twist: str
    recommended_duration_s: int
    cast: dict = field(default_factory=dict)
    beats: tuple = ()
    cta: str = ""
    flagship: bool = False

    def public(self) -> dict:
        """The catalog row shown to creators."""
        return {
            "id": self.id, "title": self.title, "style": self.style,
            "thumbnail_text": self.thumbnail_text.replace("*", "").replace(" | ", " "),
            "twist": self.twist, "recommended_duration_s": self.recommended_duration_s,
            "language": self.language, "logline": self.logline, "flagship": self.flagship,
        }


def _b(beat, visual, camera, mood, sfx, speaker, text, caption, **extra) -> dict:
    row = {"beat": beat, "visual": visual, "camera": camera, "mood": mood, "sfx": list(sfx),
           "speaker": speaker, "text": text, "caption": caption}
    row.update(extra)
    return row


V = lambda preset, **params: {"preset": preset, **params}  # noqa: E731

HINGLISH_CTA = "PART 2 KE LIYE FOLLOW KAREIN"
ENGLISH_CTA = "FOLLOW FOR PART 2"

TOPICS: tuple[Topic, ...] = (
    Topic(
        id="dadi-aaina", title="Dadi Aur Laal Kapde Wala Aaina", style="indian_village",
        language="hinglish", thumbnail_text="AAINE MEIN DADI | *RO RAHI THI!*",
        logline="The only mirror in the house stays under a red cloth, until something "
                "knocks from inside it.",
        twist="Twist 1: the Dadi crying inside the mirror is the real one, the Dadi asleep "
              "in the room is not. Twist 2: Maa has no reflection, and now two people knock "
              "from inside the glass.",
        recommended_duration_s=60,
        cast={"MAA": "maa", "DADI": "dadi", "MIRROR_DADI": "dadi", "CHINTU": "chintu"},
        cta=HINGLISH_CTA, flagship=True),
    Topic(
        id="teesri-chappal", title="Dehleez Par Teesri Jodi", style="indian_village",
        language="hinglish", thumbnail_text="YEH *CHAPPAL* | KISKI HAI?",
        logline="Two people live in the house, but every morning three pairs of slippers "
                "wait outside the door.",
        twist="Twist 1: the wet third pair belongs to the narrator, who never came back "
              "from the river. Twist 2: this morning there is a fourth, child-sized pair.",
        recommended_duration_s=55, cast={"PAPA": "papa"}, cta=HINGLISH_CTA,
        beats=(
            _b("hook", V("door_slippers", pairs=3), "slow_push", "moon_blue", ["drone"],
               "NARRATOR", "Hamare ghar mein do log rehte hain. Par har subah darwaze ke "
               "bahar... teen jodi chappal milti hai.",
               "GHAR MEIN *DO LOG* | PAR BAHAR... | *TEEN JODI* CHAPPAL"),
            _b("setup", V("closeup", who="papa", expression="stern"), "static", "diya_warm",
               ["drone"], "PAPA", "Teesri jodi ko haath mat lagana. Jiski hai, woh khud le "
               "jayega.", "TEESRI JODI KO | HAATH *MAT LAGANA*"),
            _b("escalation", V("door_slippers", pairs=3, wet=True), "zoom_in", "dark_dread",
               ["drone", "heartbeat"], "NARRATOR", "Woh chappal hamesha geeli hoti thi. "
               "Jaise koi abhi abhi nadi se nikla ho.",
               "CHAPPAL HAMESHA *GEELI* | JAISE KOI *NADI* SE NIKLA"),
            _b("escalation", V("village_night", figure=True), "pan_left", "moon_blue",
               ["drone", "heartbeat", "wind"], "NARRATOR", "Ek raat main jaagta raha. Aadhi "
               "raat ko... koi nange pair aangan mein aaya.",
               "AADHI RAAT KO... | KOI *NANGE PAIR* AAYA"),
            _b("twist_1", V("closeup", who="papa", expression="crying"), "slow_push",
               "diya_warm", ["drone", "heavy_hit"], "PAPA", "Woh chappal teri hai, beta. Tu "
               "pichhle saawan nadi se wapas nahi aaya tha.",
               "WOH CHAPPAL *TERI* HAI | TU *WAPAS* NAHI AAYA THA"),
            _b("escalation", V("door_slippers", pairs=3, wet=True), "slow_push", "dark_dread",
               ["drone", "heartbeat"], "NARRATOR", "Tab samajh aaya. Main roz raat... "
               "darwaze ke bahar hi khada rehta hoon.",
               "MAIN ROZ RAAT... | *BAHAR* HI KHADA HOON"),
            _b("twist_2", V("door_slippers", pairs=4), "zoom_in", "reveal_flash",
               ["drone", "heavy_hit"], "NARRATOR", "Par aaj subah wahan chaar jodi thi. Aur "
               "chauthi... bilkul chhoti si.",
               "AAJ WAHAN *CHAAR* JODI | CHAUTHI... | BILKUL *CHHOTI* SI"),
        )),
    Topic(
        id="raat-ki-roti", title="Raat Ko Roti Mat Ginna", style="indian_village",
        language="hinglish", thumbnail_text="SAATVI *ROTI* | KISNE KHAYI?",
        logline="Amma has one rule: never count the rotis at night.",
        twist="Twist 1: Amma always cooks one roti more than the living, so the visitor "
              "does not eat from their plates. Twist 2: tonight the count matches exactly, "
              "so someone at the table is not counted among the living.",
        recommended_duration_s=55, cast={"AMMA": "amma", "PAPA": "papa"}, cta=HINGLISH_CTA,
        beats=(
            _b("hook", V("kitchen_rotis", count=7), "slow_push", "diya_warm", ["drone"],
               "NARRATOR", "Amma ka ek hi niyam tha. Raat ko roti... kabhi mat ginna.",
               "AMMA KA EK HI *NIYAM* | RAAT KO ROTI | KABHI *MAT GINNA*"),
            _b("setup", V("closeup", who="amma", expression="stern"), "static", "diya_warm",
               ["drone"], "AMMA", "Ginogi toh woh bhi gin lega... ki ghar mein kitne log "
               "hain.", "WOH BHI *GIN LEGA* | GHAR MEIN *KITNE* LOG HAIN"),
            _b("escalation", V("kitchen_rotis", count=7), "zoom_in", "dark_dread",
               ["drone", "heartbeat"], "NARRATOR", "Us raat maine gin li. Hum chhe log the. "
               "Rotiyan saat.", "HUM *CHHE* LOG THE | ROTIYAN *SAAT*"),
            _b("escalation", V("kitchen_rotis", count=7, missing=True), "slow_push",
               "dark_dread", ["drone", "heartbeat"], "NARRATOR", "Subah saatvi roti aadhi "
               "khayi hui mili. Daant ke nishaan... kisi insaan ke nahi the.",
               "SAATVI ROTI *AADHI KHAYI* | DAANT KE NISHAAN... | *INSAAN* KE NAHI THE"),
            _b("twist_1", V("room_characters", characters=[
                {"who": "amma", "expression": "worried", "hold_diya": True}]), "slow_push",
               "diya_warm", ["drone", "heavy_hit"], "AMMA", "Ek roti hamesha zyada banti "
               "hai. Taaki woh hamari thali se na khaye.",
               "EK ROTI HAMESHA *ZYADA* | TAAKI WOH | HAMARI *THALI* SE NA KHAYE"),
            _b("twist_2", V("kitchen_rotis", count=6), "zoom_in", "reveal_flash",
               ["drone", "heavy_hit"], "NARRATOR", "Aaj rotiyan poori chhe hain. Barabar. "
               "Matlab mez par baitha koi ek... ginti mein nahi aata.",
               "AAJ ROTIYAN *BARABAR* HAIN | KOI EK... | *GINTI* MEIN NAHI AATA"),
            _b("outro", V("closeup", who="papa", expression="creepy_smile"), "zoom_in",
               "dark_dread", ["drone", "heartbeat"], "NARRATOR", "Aur Papa ne aaj pehli "
               "baar poocha... kitni bani hain?",
               "PAPA NE *PEHLI BAAR* POOCHA | *KITNI* BANI HAIN?"),
        )),
    Topic(
        id="kuen-ki-awaaz", title="Kuen Ne Mera Naam Liya", style="indian_village",
        language="hinglish", thumbnail_text="KUEN MEIN | *KAUN* BOLA?",
        logline="The village well does not echo. It answers, a little before you speak.",
        twist="Twist 1: the well calls for help in the narrator's own voice before he has "
              "said a word. Twist 2: the well plays what is still to come, and the scream "
              "has not happened yet.",
        recommended_duration_s=50, cast={"WELL_VOICE": "chintu"}, cta=HINGLISH_CTA,
        beats=(
            _b("hook", V("well_night"), "slow_push", "moon_blue", ["drone", "wind"],
               "NARRATOR", "Hamare gaon ka kuan goonjta nahi hai. Woh... jawab deta hai.",
               "KUAN *GOONJTA* NAHI | WOH... | *JAWAB* DETA HAI"),
            _b("setup", V("village_night"), "pan_left", "moon_blue", ["drone", "wind"],
               "NARRATOR", "Bachche usme naam pukarte the. Aur kuan wahi naam bolta tha... "
               "thoda pehle.", "KUAN WAHI NAAM BOLTA | THODA *PEHLE*"),
            _b("escalation", V("well_night", rope_taut=True), "zoom_in", "dark_dread",
               ["drone", "heartbeat"], "NARRATOR", "Maine dheere se poocha, kaun hai? Par "
               "awaaz... mere bolne se pehle aa chuki thi.",
               "MAINE POOCHA *KAUN HAI?* | AWAAZ... | MERE BOLNE SE *PEHLE*"),
            _b("escalation", V("closeup", who="chintu", expression="scared"), "zoom_in",
               "mirror_cold", ["drone", "heartbeat"], "WELL_VOICE", "Rassi mat chhodna.",
               "*RASSI* MAT CHHODNA", voice_fx="behind_glass"),
            _b("twist_1", V("well_night", hand=True), "slow_push", "mirror_cold",
               ["drone", "heavy_hit"], "NARRATOR", "Phir kuen ne meri hi awaaz mein kaha, "
               "bachao. Maine toh kuch kaha hi nahi tha.",
               "MERI HI *AWAAZ* MEIN | *BACHAO* | MAINE KUCH KAHA HI NAHI"),
            _b("twist_2", V("well_night", rope_taut=True, hand=True), "zoom_in",
               "reveal_flash", ["drone", "heavy_hit"], "NARRATOR", "Tab samjha. Kuan aage "
               "ki awaaz sunata hai. Aur meri cheekh... abhi baaki hai.",
               "KUAN *AAGE* KI AWAAZ SUNATA | MERI CHEEKH... | ABHI *BAAKI* HAI"),
            _b("outro", V("well_night", rope_taut=True, hand=True), "shake", "dark_dread",
               ["drone", "heartbeat", "creak"], "NARRATOR", "Aur tabhi... neeche se kisi ne "
               "rassi kheenchi.", "NEECHE SE KISI NE | *RASSI KHEENCHI*"),
        )),
    Topic(
        id="dadi-ki-choti", title="Dadi Ki Choti Mat Kholna", style="indian_village",
        language="hinglish", thumbnail_text="DADI KI *CHOTI* | KHUL GAYI!",
        logline="Dadi has not untied her braid in sixty years, and it is longer every "
                "morning.",
        twist="Twist 1: when the braid is cut, Dadi drops like a doll and the braid stays "
              "standing. Twist 2: Dadi never carried the braid, the braid carried Dadi, and "
              "it is looking for new hair.",
        recommended_duration_s=45, cast={"DADI": "dadi"}, cta=HINGLISH_CTA,
        beats=(
            _b("hook", V("braid_back"), "pan_down", "diya_warm", ["drone"], "NARRATOR",
               "Dadi ne saath saal se apni choti nahi kholi.",
               "*SAATH SAAL* SE | CHOTI *NAHI KHOLI*"),
            _b("setup", V("closeup", who="dadi", expression="stern"), "static", "diya_warm",
               ["drone"], "DADI", "Isko kabhi mat chhoona. Yeh meri nahi hai.",
               "ISKO *MAT CHHOONA* | YEH *MERI* NAHI HAI"),
            _b("escalation", V("braid_back", length="very_long"), "pan_down", "dark_dread",
               ["drone", "heartbeat"], "NARRATOR", "Har subah choti ek baalisht lambi hoti "
               "thi. Aur har raat... farsh par sarakti thi.",
               "HAR SUBAH AUR *LAMBI* | HAR RAAT... | FARSH PAR *SARAKTI* THI"),
            _b("escalation", V("sleeping_cot", who="dadi", expression="asleep"), "pan_left",
               "dark_dread", ["drone", "heartbeat"], "NARRATOR", "Ek raat Dadi so rahi thi. "
               "Par choti... jaag rahi thi.", "DADI *SO RAHI* THI | CHOTI... | *JAAG* RAHI THI"),
            _b("twist_1", V("braid_back", length="very_long", moving=True), "shake",
               "reveal_flash", ["drone", "heavy_hit"], "NARRATOR", "Maine kainchi chalayi. "
               "Dadi gudiya ki tarah gir padi. Choti khadi rahi.",
               "MAINE *KAINCHI* CHALAYI | DADI *GIR PADI* | CHOTI *KHADI* RAHI"),
            _b("twist_2", V("closeup", who="chintu", expression="shocked"), "zoom_in",
               "mirror_cold", ["drone", "heavy_hit"], "NARRATOR", "Tab samjha. Dadi choti "
               "ko nahi sambhalti thi. Choti Dadi ko chalati thi.",
               "DADI CHOTI KO NAHI | *CHOTI* DADI KO | *CHALATI* THI"),
            _b("outro", V("braid_back", length="very_long", moving=True), "zoom_in",
               "dark_dread", ["drone", "heartbeat"], "NARRATOR", "Aur ab woh... mere baalon "
               "ki taraf badh rahi hai.", "AB WOH... | *MERE BAALON* KI TARAF"),
        )),
    Topic(
        id="teesra-kamra", title="Teesra Kamra Band Rakhna", style="indian_village",
        language="hinglish", thumbnail_text="TAALA *ANDAR* SE | LAGA THA",
        logline="The third room is always locked, yet a lamp glows under its door every "
                "night.",
        twist="Twist 1: the lock is on the inside. Twist 2: the family is hiding in that "
              "room, and the narrator is what they locked out.",
        recommended_duration_s=45, cast={"MAA": "maa"}, cta=HINGLISH_CTA,
        beats=(
            _b("hook", V("locked_door"), "slow_push", "dark_dread", ["drone"], "NARRATOR",
               "Hamare ghar mein teen kamre hain. Teesre par... hamesha taala rehta hai.",
               "GHAR MEIN *TEEN* KAMRE | TEESRE PAR... | HAMESHA *TAALA*"),
            _b("setup", V("room_characters", characters=[
                {"who": "maa", "expression": "stern", "hold_diya": True}]), "static",
               "diya_warm", ["drone"], "MAA", "Us kamre ke paas mat jaana. Wahan koi nahi "
               "rehta.", "US KAMRE KE PAAS | *MAT JAANA*"),
            _b("escalation", V("locked_door", glow=True), "zoom_in", "dark_dread",
               ["drone", "heartbeat"], "NARRATOR", "Par har raat darwaze ke neeche se "
               "roshni aati thi. Aur dheemi si... lori.",
               "DARWAZE KE NEECHE *ROSHNI* | AUR DHEEMI SI... | *LORI*"),
            _b("escalation", V("locked_door", glow=True, shadow_feet=True), "slow_push",
               "dark_dread", ["drone", "heartbeat", "creak"], "NARRATOR", "Maine jhuk kar "
               "dekha. Roshni mein... do pairon ki parchhai thi.",
               "ROSHNI MEIN... | *DO PAIRON* KI PARCHHAI"),
            _b("twist_1", V("locked_door"), "zoom_in", "reveal_flash", ["drone", "heavy_hit"],
               "NARRATOR", "Phir maine taala dekha. Chaabi ka chhed is taraf nahi tha. "
               "Taala andar se laga tha.",
               "CHAABI KA CHHED | IS TARAF *NAHI* THA | TAALA *ANDAR* SE LAGA THA"),
            _b("twist_2", V("closeup", who="maa", expression="crying"), "slow_push",
               "mirror_cold", ["drone", "heavy_hit"], "MAA", "Woh phir darwaze par hai. "
               "Bachchon, awaaz mat karna.", "WOH PHIR *DARWAZE* PAR HAI | AWAAZ *MAT KARNA*",
               voice_fx="behind_glass"),
            _b("outro", V("locked_door", glow=True, shadow_feet=True), "zoom_in",
               "dark_dread", ["drone", "heartbeat"], "NARRATOR", "Us din samjha. Woh mujhse "
               "chhupe hain.", "WOH *MUJHSE* | CHHUPE HAIN"),
        )),
    Topic(
        id="aadhi-raat-ka-jhoola", title="Aadhi Raat Ka Jhoola", style="indian_village",
        language="hinglish", thumbnail_text="JHOOLA *KHUD* | HIL RAHA THA",
        logline="The swing on the old peepal moves at midnight, wind or no wind.",
        twist="Twist 1: someone is pushing the swing, and only the pusher leaves "
              "footprints. Twist 2: the footprints fit the narrator's own feet.",
        recommended_duration_s=50, cast={}, cta=HINGLISH_CTA,
        beats=(
            _b("hook", V("swing_tree", tilt=14), "slow_push", "moon_blue", ["drone", "wind"],
               "NARRATOR", "Peepal ka jhoola raat ko akela jhoolta hai. Hawa ho... ya na ho.",
               "JHOOLA RAAT KO | *AKELA* JHOOLTA HAI"),
            _b("setup", V("village_night"), "pan_left", "moon_blue", ["drone", "wind"],
               "NARRATOR", "Bade kehte the, aadhi raat ke baad us taraf mat dekhna.",
               "AADHI RAAT KE BAAD | US TARAF *MAT DEKHNA*"),
            _b("escalation", V("swing_tree", occupied=True, tilt=-12), "zoom_in",
               "dark_dread", ["drone", "heartbeat", "creak"], "NARRATOR", "Ek raat maine "
               "dekha. Jhoole par koi baitha tha. Chhota sa. Bina parchhai ka.",
               "JHOOLE PAR *KOI* BAITHA THA | CHHOTA SA | BINA *PARCHHAI* KA"),
            _b("escalation", V("swing_tree", occupied=True, tilt=16), "shake", "dark_dread",
               ["drone", "heartbeat", "creak"], "NARRATOR", "Aur har jhonke par... koi use "
               "peeche se dhakka de raha tha.", "KOI PEECHE SE | *DHAKKA* DE RAHA THA"),
            _b("twist_1", V("swing_tree"), "pan_down", "moon_blue", ["drone", "heavy_hit"],
               "NARRATOR", "Subah mitti mein pairon ke nishaan the. Sirf dhakka dene wale "
               "ke.", "MITTI MEIN *NISHAAN* THE | SIRF *DHAKKA* DENE WALE KE"),
            _b("twist_2", V("closeup", who="chintu", expression="shocked"), "zoom_in",
               "reveal_flash", ["drone", "heavy_hit"], "NARRATOR", "Maine apna pair rakh "
               "kar dekha. Nishaan... bilkul mere the.",
               "APNA PAIR RAKHA | NISHAAN... | BILKUL *MERE* THE"),
            _b("outro", V("swing_tree", occupied=True, tilt=10), "slow_push", "dark_dread",
               ["drone", "heartbeat"], "NARRATOR", "Mujhe kuch yaad nahi. Par meri "
               "hatheliyon par... rassi ke nishaan hain.",
               "MUJHE KUCH *YAAD* NAHI | HATHELIYON PAR... | *RASSI* KE NISHAAN"),
        )),
    Topic(
        id="diya-mat-bujhana", title="Yeh Diya Mat Bujhana", style="indian_village",
        language="hinglish", thumbnail_text="DIYA *BUJHA* | TOH...",
        logline="One lamp in the house has burned for three generations, and the shadows "
                "on the wall do not add up.",
        twist="Twist 1: there is one shadow more than there are people. Twist 2: when the "
              "lamp dies and is relit the count matches, because one person is gone.",
        recommended_duration_s=55, cast={"AMMA": "amma"}, cta=HINGLISH_CTA,
        beats=(
            _b("hook", V("room_characters", characters=[
                {"who": "amma", "expression": "neutral", "hold_diya": True}]), "slow_push",
               "diya_warm", ["drone"], "NARRATOR", "Amma ek diya kabhi bujhne nahi deti "
               "thi. Teen peedhiyon se.", "EK DIYA KABHI | *BUJHNE* NAHI DIYA | *TEEN "
               "PEEDHIYON* SE"),
            _b("setup", V("closeup", who="amma", expression="stern", hold_diya=True),
               "static", "diya_warm", ["drone"], "AMMA", "Jab tak yeh jalta hai, woh sirf "
               "dekhta hai.", "JAB TAK YEH *JALTA* HAI | WOH SIRF *DEKHTA* HAI"),
            _b("escalation", V("room_characters", characters=[
                {"who": "chintu", "expression": "worried"}]), "pan_up", "diya_warm",
               ["drone", "heartbeat"], "NARRATOR", "Maine deewar par parchhaiyan gini. Hum "
               "chaar the. Parchhaiyan paanch.", "HUM *CHAAR* THE | PARCHHAIYAN *PAANCH*"),
            _b("escalation", V("doorway", empty=True), "zoom_in", "dark_dread",
               ["drone", "heartbeat"], "NARRATOR", "Paanchvi kabhi hilti nahi thi. Bas "
               "darwaze ke paas khadi rehti thi.",
               "PAANCHVI *HILTI* NAHI THI | BAS *DARWAZE* KE PAAS"),
            _b("twist_1", V("closeup", who="chintu", expression="scared"), "shake",
               "dark_dread", ["drone", "breath_fog"], "NARRATOR", "Us raat tel khatam ho "
               "gaya. Lau kaanpi... aur bujh gayi.",
               "TEL *KHATAM* HO GAYA | LAU KAANPI... | AUR *BUJH GAYI*"),
            _b("twist_2", V("room_characters", characters=[
                {"who": "chintu", "expression": "shocked", "hold_diya": True}]), "zoom_in",
               "reveal_flash", ["drone", "heavy_hit"], "NARRATOR", "Jab diya phir jala, "
               "parchhaiyan chaar thi. Barabar. Par hum... teen reh gaye the.",
               "PARCHHAIYAN *CHAAR* THI | PAR HUM... | *TEEN* REH GAYE THE"),
            _b("outro", V("room_characters", characters=[
                {"who": "chintu", "expression": "blank", "hold_diya": True}]), "slow_push",
               "dark_dread", ["drone", "heartbeat"], "NARRATOR", "Amma kahan gayi, kisi ko "
               "yaad nahi. Par diya... ab main jalata hoon.",
               "AMMA KAHAN GAYI? | DIYA... | AB *MAIN* JALATA HOON"),
        )),
    Topic(
        id="lookout-radio", title="The Lookout Tower Radio", style="western_documentary",
        language="english", thumbnail_text="TOWER 9 *BURNED* | IN 1962",
        logline="A fire lookout logs the same radio call every night at 2:10, from a "
                "tower that no longer exists.",
        twist="Twist 1: the voice from the burned tower has been giving tomorrow's weather, "
              "correctly, every night. Twist 2: its last report is about the listener's own "
              "tower, and the fire is beneath her.",
        recommended_duration_s=45, cast={"RADIO_VOICE": "keeper", "LOOKOUT": "ranger"},
        cta=ENGLISH_CTA,
        beats=(
            _b("hook", V("lookout_tower"), "slow_push", "moon_blue", ["drone", "wind"],
               "NARRATOR", "Every night at ten past two, a fire lookout on Harrow Ridge logs "
               "the same radio call.", "EVERY NIGHT AT *2:10* | THE SAME *RADIO CALL*"),
            _b("setup", V("radio_desk", signal=True), "zoom_in", "diya_warm",
               ["drone", "radio_static"], "RADIO_VOICE", "Tower Nine to Tower Four. Wind is "
               "from the north. All clear.", "TOWER NINE TO TOWER FOUR | *ALL CLEAR*",
               voice_fx="radio"),
            _b("escalation", V("lookout_tower", second_light=True), "pan_left", "moon_blue",
               ["drone", "heartbeat"], "NARRATOR", "There is no Tower Nine. It burned to the "
               "ground in 1962.", "THERE IS NO *TOWER NINE* | IT BURNED IN *1962*"),
            _b("escalation", V("radio_desk", signal=True, who="ranger"), "slow_push",
               "diya_warm", ["drone", "heartbeat"], "NARRATOR", "The new lookout checked the "
               "old logs. The voice gave tomorrow's weather. Every time. Correctly.",
               "THE VOICE GAVE | *TOMORROW'S* WEATHER | EVERY TIME. *CORRECTLY.*"),
            _b("twist_1", V("closeup", who="ranger", expression="scared"), "zoom_in",
               "mirror_cold", ["drone", "radio_static", "heavy_hit"], "RADIO_VOICE",
               "Tower Four, I can see your light. Why is it orange?",
               "I CAN SEE *YOUR LIGHT* | WHY IS IT *ORANGE?*", voice_fx="radio"),
            _b("twist_2", V("lookout_tower"), "zoom_in", "reveal_flash",
               ["drone", "heavy_hit"], "NARRATOR", "She looked out of the window. The ridge "
               "was dark. The fire was not out there.",
               "THE RIDGE WAS *DARK* | THE FIRE WAS | *NOT OUT THERE*"),
            _b("outro", V("closeup", who="ranger", expression="shocked"), "shake",
               "dark_dread", ["drone", "radio_static"], "RADIO_VOICE", "It is under you.",
               "IT IS *UNDER YOU*", voice_fx="radio"),
        )),
    Topic(
        id="ghost-carriage", title="The Carriage on Hollow Mile",
        style="western_documentary", language="english",
        thumbnail_text="DON'T *WAVE* | AT THE CARRIAGE",
        logline="On foggy nights a silent black carriage still runs an old coach road, "
                "and the locals keep one rule.",
        twist="Twist 1: the carriage stops for anyone who waves, and nobody is driving it. "
              "Twist 2: the passenger at the window is the person who waved, decades older.",
        recommended_duration_s=55, cast={"OLD_MAN": "keeper"}, cta=ENGLISH_CTA,
        beats=(
            _b("hook", V("foggy_road"), "slow_push", "moon_blue", ["drone", "wind"],
               "NARRATOR", "On foggy nights, a black carriage still runs the Hollow Mile. "
               "The locals have one rule.", "A *BLACK CARRIAGE* | STILL RUNS | THE *HOLLOW "
               "MILE*"),
            _b("setup", V("closeup", who="keeper", expression="stern"), "static",
               "diya_warm", ["drone"], "OLD_MAN", "Let it pass. And whatever you do, do not "
               "wave.", "LET IT PASS | DO *NOT WAVE*"),
            _b("escalation", V("foggy_road", carriage=True), "zoom_in", "moon_blue",
               ["drone", "heartbeat"], "NARRATOR", "It has two lanterns, four wheels, and no "
               "sound at all. No hooves. No horse.",
               "TWO *LANTERNS* | NO SOUND AT ALL | NO *HORSE*"),
            _b("escalation", V("foggy_road", carriage=True, figure=True), "slow_push",
               "dark_dread", ["drone", "heartbeat"], "NARRATOR", "One traveller thought it "
               "was a joke. He raised his hand.", "HE THOUGHT IT A *JOKE* | HE *RAISED* "
               "HIS HAND"),
            _b("twist_1", V("foggy_road", carriage=True, figure=True), "zoom_in",
               "reveal_flash", ["drone", "heavy_hit"], "NARRATOR", "The carriage stopped. "
               "The driver's seat was empty.", "THE CARRIAGE *STOPPED* | THE DRIVER'S SEAT | "
               "WAS *EMPTY*"),
            _b("twist_2", V("closeup", who="traveller", expression="shocked"), "zoom_in",
               "mirror_cold", ["drone", "heavy_hit"], "NARRATOR", "Then the passenger leaned "
               "to the window. It was him. Forty years older, and smiling.",
               "THE PASSENGER LEANED OUT | IT WAS *HIM* | *FORTY YEARS* OLDER"),
            _b("outro", V("foggy_road", carriage=True), "slow_push", "dark_dread",
               ["drone", "heartbeat"], "NARRATOR", "Nobody waves on the Hollow Mile any "
               "more. But the carriage still slows down.",
               "NOBODY WAVES ANY MORE | BUT IT STILL | *SLOWS DOWN*"),
        )),
    Topic(
        id="night-intercom", title="Room 4 Is Calling", style="western_documentary",
        language="english", thumbnail_text="ROOM 4 | IS *EMPTY*",
        logline="At 3 a.m. the intercom on a night ward lights up from a room that was "
                "sealed years ago.",
        twist="Twist 1: the voice asks by name for a nurse nobody knew was on shift. Twist "
              "2: on the recording, a second voice speaks first, and it is the nurse's own.",
        recommended_duration_s=55, cast={"INTERCOM": "nurse", "MARA": "nurse"},
        cta=ENGLISH_CTA,
        beats=(
            _b("hook", V("corridor_intercom"), "slow_push", "dark_dread", ["drone"],
               "NARRATOR", "At three in the morning, the intercom on the night ward lit up. "
               "Room four.", "AT *3 A.M.* | THE INTERCOM LIT UP | *ROOM FOUR*"),
            _b("setup", V("corridor_intercom", led="red"), "pan_left", "dark_dread",
               ["drone", "heartbeat"], "NARRATOR", "Room four was sealed when the east wing "
               "closed. There is no bed in it. No power.",
               "ROOM FOUR WAS *SEALED* | NO BED | NO *POWER*"),
            _b("escalation", V("closeup", who="nurse", expression="worried"), "zoom_in",
               "mirror_cold", ["drone", "radio_static"], "INTERCOM", "Nurse Mara? Could you "
               "come in, please?", "NURSE *MARA?* | COULD YOU *COME IN?*", voice_fx="radio"),
            _b("escalation", V("corridor_intercom", door_open=True), "slow_push",
               "dark_dread", ["drone", "heartbeat"], "NARRATOR", "Mara works days. She had "
               "swapped onto that shift three hours earlier. Nobody knew.",
               "MARA WORKS *DAYS* | SHE HAD JUST SWAPPED | *NOBODY* KNEW"),
            _b("twist_1", V("corridor_intercom", door_open=True, led="red"), "zoom_in",
               "reveal_flash", ["drone", "heavy_hit", "creak"], "NARRATOR", "She walked to "
               "room four. The door was already open. The room was empty.",
               "THE DOOR WAS | ALREADY *OPEN* | THE ROOM WAS *EMPTY*"),
            _b("twist_2", V("radio_desk", signal=True), "slow_push", "diya_warm",
               ["drone", "radio_static", "heavy_hit"], "NARRATOR", "In the morning they "
               "played the recording back. Before the call, there was another voice.",
               "THEY PLAYED IT BACK | THERE WAS | *ANOTHER VOICE*"),
            _b("outro", V("closeup", who="nurse", expression="shocked"), "zoom_in",
               "dark_dread", ["drone", "radio_static"], "INTERCOM", "It was Mara. Saying: "
               "do not let her in.", "IT WAS *MARA* | DO *NOT* LET HER IN",
               voice_fx="radio"),
        )),
    Topic(
        id="lighthouse-log", title="The Keeper's Last Entry", style="western_documentary",
        language="english", thumbnail_text="THE INK WAS | *STILL WET*",
        logline="An abandoned lighthouse still has its logbook on the desk, and the "
                "newest page is dated today.",
        twist="Twist 1: the fresh entry describes the stranger who is reading it. Twist 2: "
              "the dead lamp starts to turn, and the page has one more line.",
        recommended_duration_s=45, cast={"KEEPER": "keeper"}, cta=ENGLISH_CTA,
        beats=(
            _b("hook", V("lighthouse", beam=False), "slow_push", "moon_blue",
               ["drone", "wind"], "NARRATOR", "The Corran Point light was abandoned in 1931. "
               "Its logbook is still on the desk.",
               "ABANDONED IN *1931* | THE *LOGBOOK* | IS STILL ON THE DESK"),
            _b("setup", V("radio_desk"), "zoom_in", "diya_warm", ["drone"], "NARRATOR",
               "The last entry reads: lamp failing. Someone is on the stairs.",
               "LAMP FAILING | *SOMEONE* IS | ON THE *STAIRS*"),
            _b("escalation", V("lighthouse", beam=False), "pan_up", "dark_dread",
               ["drone", "heartbeat", "wind"], "NARRATOR", "A surveyor opened it last "
               "winter. There was a newer page.", "A SURVEYOR OPENED IT | THERE WAS | A "
               "*NEWER PAGE*"),
            _b("escalation", V("closeup", who="traveller", expression="worried"), "zoom_in",
               "diya_warm", ["drone", "heartbeat"], "NARRATOR", "It had that day's date. The "
               "ink was still wet.", "THAT DAY'S *DATE* | THE INK WAS | *STILL WET*"),
            _b("twist_1", V("radio_desk", who="traveller"), "slow_push", "mirror_cold",
               ["drone", "heavy_hit"], "KEEPER", "A stranger has come up. He is reading "
               "this now.", "A *STRANGER* HAS COME UP | HE IS READING | THIS *NOW*",
               voice_fx="behind_glass"),
            _b("twist_2", V("lighthouse", beam=True), "zoom_in", "reveal_flash",
               ["drone", "heavy_hit", "creak"], "NARRATOR", "Below him, the lamp that had "
               "been dead for ninety years began to turn.",
               "DEAD FOR *NINETY YEARS* | THE LAMP | BEGAN TO *TURN*"),
            _b("outro", V("closeup", who="traveller", expression="scared"), "shake",
               "dark_dread", ["drone", "heartbeat"], "NARRATOR", "The page had one more "
               "line. He should not look behind him.",
               "ONE MORE LINE | DO *NOT* LOOK | *BEHIND YOU*"),
        )),
)

_BY_ID = {t.id: t for t in TOPICS}


def all_topics(style: str | None = None) -> list[Topic]:
    return [t for t in TOPICS if style in (None, "", "all") or t.style == style]


def get_topic(topic_id: str) -> Topic:
    if topic_id not in _BY_ID:
        known = ", ".join(sorted(_BY_ID))
        raise KeyError(f"unknown topic {topic_id!r}; choose one of: {known}")
    return _BY_ID[topic_id]


def catalog(style: str | None = None) -> list[dict]:
    return [t.public() for t in all_topics(style)]


def format_table(style: str | None = None) -> str:
    """Plain-text topic table for the CLI and for Claude to show a creator."""
    rows = all_topics(style)
    lines = []
    for group_style, label in STYLES.items():
        group = [t for t in rows if t.style == group_style]
        if not group:
            continue
        lines.append(f"\n{label}")
        lines.append(f'{"#":>2}  {"id":<22} {"title":<34} {"sec":>3}  thumbnail text')
        for topic in group:
            n = TOPICS.index(topic) + 1
            star = " *" if topic.flagship else ""
            thumb = topic.thumbnail_text.replace("*", "").replace(" | ", " ")
            lines.append(f"{n:>2}  {topic.id:<22} {(topic.title + star):<34} "
                         f"{topic.recommended_duration_s:>3}  {thumb}")
            lines.append(f"      twist: {topic.twist}")
    lines.append("\n* finished flagship script. All stories are original fiction; never "
                 "label them as true stories.")
    return "\n".join(lines).lstrip("\n")


def as_dict(topic: Topic) -> dict:
    return asdict(topic)

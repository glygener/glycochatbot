"""Fixed replies in other languages, for the free option only.

Its small model often left these in English, or wrote an answer of its own in their place. OpenAI
translates them while planning (see ``_IN_ENGLISH`` in generator.py). For each language: the question
is off-topic, no answer was found or the topic is missing, a preference was saved.
"""

_REPLIES = {
    "Arabic": (
        "يمكنني المساعدة فقط في أسئلة علم الأحياء السكري. يرجى طرح سؤال في هذا المجال.",
        "لم أجد معلومات كافية للإجابة. يرجى كتابة السؤال كاملاً مع ذكر موضوعه، مثل الغليكان أو الإنزيم أو المرض.",
        "حسنًا، سألتزم بذلك في هذه المحادثة."),
    "Bengali": (
        "আমি শুধু গ্লাইকোবায়োলজির প্রশ্নে সাহায্য করতে পারি। অনুগ্রহ করে গ্লাইকোবায়োলজি নিয়ে প্রশ্ন করুন।",
        "উত্তর দেওয়ার মতো যথেষ্ট তথ্য পাইনি। অনুগ্রহ করে পুরো প্রশ্নটি লিখুন এবং বিষয়টি উল্লেখ করুন, যেমন গ্লাইকান, এনজাইম বা রোগ।",
        "ঠিক আছে, এই চ্যাটে আমি এটি মেনে চলব।"),
    "Chinese": (
        "我只能回答糖生物学方面的问题。请提出一个糖生物学问题。",
        "我没有找到足够的信息来回答。请写出完整的问题并说明主题，例如聚糖、酶或疾病。",
        "好的，在本次对话中我会照此回答。"),
    "Czech": (
        "Mohu pomoci pouze s otázkami z glykobiologie. Položte prosím otázku z glykobiologie.",
        "Nenašel jsem dost informací pro odpověď. Napište prosím celou otázku a uveďte, čeho se týká, například glykanu, enzymu nebo nemoci.",
        "Dobře, v tomto chatu se toho budu držet."),
    "Danish": (
        "Jeg kan kun hjælpe med spørgsmål om glykobiologi. Stil venligst et spørgsmål om glykobiologi.",
        "Jeg fandt ikke nok information til at svare. Skriv venligst hele spørgsmålet, og nævn emnet, for eksempel glykanen, enzymet eller sygdommen.",
        "Forstået. Det holder jeg mig til i denne chat."),
    "Dutch": (
        "Ik kan alleen helpen met vragen over glycobiologie. Stel alstublieft een vraag over glycobiologie.",
        "Ik heb niet genoeg informatie gevonden om te antwoorden. Stel alstublieft de volledige vraag en noem het onderwerp, bijvoorbeeld de glycaan, het enzym of de ziekte.",
        "Begrepen. Daar houd ik me in deze chat aan."),
    "Finnish": (
        "Voin auttaa vain glykobiologian kysymyksissä. Esitä glykobiologiaan liittyvä kysymys.",
        "En löytänyt tarpeeksi tietoa vastaukseen. Kirjoita koko kysymys ja mainitse sen aihe, esimerkiksi glykaani, entsyymi tai sairaus.",
        "Selvä. Noudatan tätä tässä keskustelussa."),
    "French": (
        "Je peux seulement répondre aux questions de glycobiologie. Veuillez poser une question de glycobiologie.",
        "Je n'ai pas trouvé assez d'informations pour répondre. Veuillez écrire la question complète et préciser son sujet, par exemple le glycane, l'enzyme ou la maladie.",
        "C'est noté. Je m'y tiendrai dans cette conversation."),
    "German": (
        "Ich kann nur bei Fragen zur Glykobiologie helfen. Bitte stellen Sie eine Frage zur Glykobiologie.",
        "Ich habe nicht genug Informationen für eine Antwort gefunden. Bitte stellen Sie die vollständige Frage und nennen Sie das Thema, zum Beispiel das Glykan, das Enzym oder die Krankheit.",
        "Verstanden. Daran halte ich mich in diesem Chat."),
    "Greek": (
        "Μπορώ να βοηθήσω μόνο με ερωτήσεις γλυκοβιολογίας. Παρακαλώ κάντε μια ερώτηση γλυκοβιολογίας.",
        "Δεν βρήκα αρκετές πληροφορίες για να απαντήσω. Παρακαλώ γράψτε ολόκληρη την ερώτηση και αναφέρετε το θέμα, για παράδειγμα τη γλυκάνη, το ένζυμο ή τη νόσο.",
        "Εντάξει, θα το τηρώ σε αυτή τη συνομιλία."),
    "Hebrew": (
        "אני יכול לעזור רק בשאלות בגליקוביולוגיה. אנא שאלו שאלה בתחום הגליקוביולוגיה.",
        "לא מצאתי מספיק מידע כדי לענות. אנא כתבו את השאלה המלאה וציינו את הנושא, למשל הגליקן, האנזים או המחלה.",
        "הבנתי. כך אעשה בשיחה הזו."),
    "Hindi": (
        "मैं केवल ग्लाइकोबायोलॉजी के प्रश्नों में मदद कर सकता हूँ। कृपया ग्लाइकोबायोलॉजी का प्रश्न पूछें।",
        "उत्तर देने के लिए पर्याप्त जानकारी नहीं मिली। कृपया पूरा प्रश्न लिखें और उसका विषय बताएँ, जैसे ग्लाइकन, एंज़ाइम या रोग।",
        "ठीक है, इस चैट में मैं इसका पालन करूँगा।"),
    "Hungarian": (
        "Csak glikobiológiai kérdésekben tudok segíteni. Kérem, tegyen fel egy glikobiológiai kérdést.",
        "Nem találtam elég információt a válaszhoz. Kérem, írja le a teljes kérdést, és nevezze meg a témát, például a glikánt, az enzimet vagy a betegséget.",
        "Rendben, ebben a beszélgetésben ehhez tartom magam."),
    "Indonesian": (
        "Saya hanya dapat membantu pertanyaan tentang glikobiologi. Silakan ajukan pertanyaan glikobiologi.",
        "Saya tidak menemukan cukup informasi untuk menjawab. Silakan tulis pertanyaan lengkap dan sebutkan topiknya, misalnya glikan, enzim, atau penyakit.",
        "Baik, saya akan mengikutinya dalam percakapan ini."),
    "Italian": (
        "Posso aiutare solo con domande di glicobiologia. Per favore, fai una domanda di glicobiologia.",
        "Non ho trovato informazioni sufficienti per rispondere. Per favore, scrivi la domanda completa e indica l'argomento, per esempio il glicano, l'enzima o la malattia.",
        "D'accordo. Mi atterrò a questo in questa chat."),
    "Japanese": (
        "お答えできるのは糖鎖生物学に関する質問のみです。糖鎖生物学について質問してください。",
        "回答に十分な情報が見つかりませんでした。糖鎖、酵素、疾患などの対象を含めて、質問全体を入力してください。",
        "わかりました。このチャットではそのようにします。"),
    "Korean": (
        "당생물학에 관한 질문만 도와드릴 수 있습니다. 당생물학 질문을 해 주세요.",
        "답변에 필요한 정보를 충분히 찾지 못했습니다. 글리칸, 효소, 질병 등 주제를 포함하여 전체 질문을 적어 주세요.",
        "알겠습니다. 이 채팅에서는 그렇게 하겠습니다."),
    "Marathi": (
        "मी फक्त ग्लायकोबायोलॉजीच्या प्रश्नांमध्ये मदत करू शकतो. कृपया ग्लायकोबायोलॉजीचा प्रश्न विचारा.",
        "उत्तर देण्यासाठी पुरेशी माहिती मिळाली नाही. कृपया पूर्ण प्रश्न लिहा आणि त्याचा विषय सांगा, जसे ग्लायकन, एन्झाइम किंवा आजार.",
        "ठीक आहे, या चॅटमध्ये मी हे पाळेन."),
    "Norwegian": (
        "Jeg kan bare hjelpe med spørsmål om glykobiologi. Still gjerne et spørsmål om glykobiologi.",
        "Jeg fant ikke nok informasjon til å svare. Skriv hele spørsmålet og nevn temaet, for eksempel glykanet, enzymet eller sykdommen.",
        "Forstått. Det holder jeg meg til i denne chatten."),
    "Polish": (
        "Mogę pomóc tylko w pytaniach z glikobiologii. Proszę zadać pytanie z glikobiologii.",
        "Nie udało się znaleźć wystarczających informacji. Proszę wpisać całe pytanie i podać jego temat, na przykład glikan, enzym lub chorobę.",
        "Dobrze, będę się tego trzymać w tym czacie."),
    "Portuguese": (
        "Só posso ajudar com perguntas de glicobiologia. Por favor, faça uma pergunta de glicobiologia.",
        "Não encontrei informações suficientes para responder. Por favor, escreva a pergunta completa e indique o tema, por exemplo o glicano, a enzima ou a doença.",
        "Entendido. Vou seguir isso nesta conversa."),
    "Romanian": (
        "Pot ajuta doar cu întrebări de glicobiologie. Vă rog să puneți o întrebare de glicobiologie.",
        "Nu am găsit suficiente informații pentru a răspunde. Vă rog să scrieți întrebarea completă și să precizați subiectul, de exemplu glicanul, enzima sau boala.",
        "Am înțeles. Voi respecta acest lucru în această conversație."),
    "Russian": (
        "Я могу помочь только с вопросами по гликобиологии. Пожалуйста, задайте вопрос по гликобиологии.",
        "Не удалось найти достаточно информации для ответа. Пожалуйста, напишите вопрос полностью и укажите тему, например гликан, фермент или болезнь.",
        "Хорошо, в этом чате я буду этого придерживаться."),
    "Spanish": (
        "Solo puedo ayudar con preguntas de glicobiología. Por favor, haga una pregunta de glicobiología.",
        "No encontré información suficiente para responder. Por favor, escriba la pregunta completa e indique el tema, por ejemplo el glicano, la enzima o la enfermedad.",
        "Entendido. Lo tendré en cuenta en este chat."),
    "Swedish": (
        "Jag kan bara hjälpa till med frågor om glykobiologi. Ställ gärna en fråga om glykobiologi.",
        "Jag hittade inte tillräckligt med information för att svara. Skriv hela frågan och nämn ämnet, till exempel glykanen, enzymet eller sjukdomen.",
        "Uppfattat. Det håller jag mig till i den här chatten."),
    "Tamil": (
        "கிளைகோபயாலஜி தொடர்பான கேள்விகளுக்கு மட்டுமே என்னால் உதவ முடியும். தயவுசெய்து கிளைகோபயாலஜி பற்றிய கேள்வியைக் கேளுங்கள்.",
        "பதிலளிக்க போதுமான தகவல் கிடைக்கவில்லை. தயவுசெய்து முழுக் கேள்வியையும் எழுதி, கிளைக்கன், நொதி அல்லது நோய் போன்ற தலைப்பைக் குறிப்பிடுங்கள்.",
        "சரி, இந்த உரையாடலில் இதைப் பின்பற்றுவேன்."),
    "Thai": (
        "ฉันช่วยได้เฉพาะคำถามเกี่ยวกับไกลโคไบโอโลยี โปรดถามคำถามเกี่ยวกับไกลโคไบโอโลยี",
        "ไม่พบข้อมูลเพียงพอสำหรับคำตอบ โปรดพิมพ์คำถามให้ครบถ้วนและระบุหัวข้อ เช่น ไกลแคน เอนไซม์ หรือโรค",
        "รับทราบ ฉันจะทำตามนี้ในแชทนี้"),
    "Turkish": (
        "Yalnızca glikobiyoloji sorularında yardımcı olabilirim. Lütfen glikobiyoloji hakkında bir soru sorun.",
        "Yanıtlamak için yeterli bilgi bulamadım. Lütfen sorunun tamamını yazın ve konusunu belirtin, örneğin glikan, enzim veya hastalık.",
        "Anlaşıldı. Bu sohbette buna uyacağım."),
    "Ukrainian": (
        "Я можу допомогти лише з питаннями з глікобіології. Будь ласка, поставте питання з глікобіології.",
        "Не вдалося знайти достатньо інформації для відповіді. Будь ласка, напишіть питання повністю і вкажіть тему, наприклад глікан, фермент або хворобу.",
        "Добре, у цьому чаті я буду цього дотримуватися."),
    "Vietnamese": (
        "Tôi chỉ có thể giúp với các câu hỏi về sinh học glycan. Vui lòng đặt câu hỏi về sinh học glycan.",
        "Tôi không tìm thấy đủ thông tin để trả lời. Vui lòng viết đầy đủ câu hỏi và nêu chủ đề, ví dụ glycan, enzyme hoặc bệnh.",
        "Đã hiểu. Tôi sẽ làm theo điều này trong cuộc trò chuyện này."),
}
OFF_TOPIC, NOT_FOUND, SAVED = range(3)


def reply_in(language: str, kind: int) -> str:
    """The reply in ``language``, or nothing: then the app's English text is used."""
    texts = _REPLIES.get(language) or next((t for name, t in _REPLIES.items() if name in language.split()), None)
    return texts[kind] if texts else ""

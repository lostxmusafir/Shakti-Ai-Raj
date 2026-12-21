export type Lang = "en" | "hinglish" | "hi";

const STORAGE_KEY = "zydrakon-lang";

export const STRINGS: Record<Lang, Record<string, string>> = {
  en: {
    new_question: "New question",
    search: "Search",
    settings: "Settings",
    dashboard: "Dashboard",
    data: "Data",
    policies: "Policies",
    language: "Language",
    load_sample: "Load sample dataset",
    no_pins: "No pinned answers yet.",
    pin: "Pin to dashboard",
    pinned: "Pinned",
    download_excel: "Download Excel",
    print_pdf: "Print / PDF",
    copy_markdown: "Copy Markdown",
    dashboard_intro: "Pinned answers save only the question and query, never raw rows. Re-run any item against its data in chat.",
    data_intro: "Your files, and what’s in each column. Open one to check it before you ask.",
    policies_intro: "The rules your organisation has set. Check any file against them and get back the rows that break one.",
    account_title: "Account and settings",
    account_intro: "Who you’re signed in as, how the app looks, and whether everything is running.",
    sec_you: "You",
    sec_people: "People",
    sec_look: "Appearance",
    sec_system: "System",
    sec_keys: "Keyboard",
    hero: "What do you want to know about your data?",
    hero_sub: "Ask in English, Hindi or Hinglish. You’ll see each step as it’s worked out, and the checks behind every number.",
    first_file: "Add your first file",
    start_with: "Or start with one of these",
  },
  hinglish: {
    new_question: "Naya sawal",
    search: "Dhoondo",
    settings: "Settings",
    dashboard: "Dashboard",
    data: "Data files",
    policies: "Policies",
    language: "Bhasha",
    load_sample: "Sample data load karo",
    no_pins: "Abhi koi jawab pin nahi hai.",
    pin: "Dashboard pe pin karo",
    pinned: "Pin ho gaya",
    download_excel: "Excel download karo",
    print_pdf: "Print / PDF",
    copy_markdown: "Markdown copy karo",
    dashboard_intro: "Pin kiye jawab sirf sawal aur query rakhte hain, data ki rows nahi. Kisi bhi item ko chat mein dobara chalao.",
    data_intro: "Aapki files aur har column mein kya hai. Poochne se pehle kholkar dekh lo.",
    policies_intro: "Aapki company ke rules. Kisi file ko inse check karo aur todne wali rows dekho.",
    account_title: "Account aur settings",
    account_intro: "Aap kis account se ho, app kaisi dikhe, aur sab chal raha hai ya nahi.",
    sec_you: "Aap",
    sec_people: "Log",
    sec_look: "Look",
    sec_system: "System",
    sec_keys: "Keyboard",
    hero: "Apne data ke baare mein kya jaanna hai?",
    hero_sub: "English, Hindi ya Hinglish mein poocho. Har step aur har number ki jaanch saamne dikhegi.",
    first_file: "Pehli file daalo",
    start_with: "Ya inme se shuru karo",
  },
  hi: {
    new_question: "नया सवाल",
    search: "खोजें",
    settings: "सेटिंग्स",
    dashboard: "डैशबोर्ड",
    data: "डेटा",
    policies: "नीतियाँ",
    language: "भाषा",
    load_sample: "सैंपल डेटा लोड करें",
    no_pins: "अभी कोई जवाब पिन नहीं किया गया है।",
    pin: "डैशबोर्ड पर पिन करें",
    pinned: "पिन किया गया",
    download_excel: "Excel डाउनलोड करें",
    print_pdf: "प्रिंट / PDF",
    copy_markdown: "Markdown कॉपी करें",
    dashboard_intro: "पिन किए जवाब सिर्फ़ सवाल और क्वेरी रखते हैं, डेटा की पंक्तियाँ नहीं। किसी को भी चैट में दोबारा चलाएँ।",
    data_intro: "आपकी फ़ाइलें और हर कॉलम में क्या है। पूछने से पहले खोलकर देख लें।",
    policies_intro: "आपकी संस्था के नियम। किसी फ़ाइल को इनसे जाँचें और नियम तोड़ने वाली पंक्तियाँ देखें।",
    account_title: "खाता और सेटिंग्स",
    account_intro: "आप किस खाते से हैं, ऐप कैसा दिखे, और सब चल रहा है या नहीं।",
    sec_you: "आप",
    sec_people: "लोग",
    sec_look: "रूप-रंग",
    sec_system: "सिस्टम",
    sec_keys: "कीबोर्ड",
    hero: "अपने डेटा के बारे में क्या जानना है?",
    hero_sub: "अंग्रेज़ी, हिन्दी या हिंग्लिश में पूछें। हर कदम और हर संख्या की जाँच सामने दिखेगी।",
    first_file: "पहली फ़ाइल जोड़ें",
    start_with: "या इनमें से शुरू करें",
  },
};

export function t(lang: Lang, key: string): string {
  return STRINGS[lang]?.[key] ?? STRINGS.en[key] ?? key;
}

export function getSavedLang(): Lang {
  if (typeof window === "undefined") return "en";
  const value = localStorage.getItem(STORAGE_KEY);
  return value === "hinglish" || value === "hi" ? value : "en";
}

export function saveLang(lang: Lang): void {
  if (typeof window !== "undefined") {
    localStorage.setItem(STORAGE_KEY, lang);
    document.documentElement.lang = lang === "hi" ? "hi" : "en";
    window.dispatchEvent(new Event("zydrakon-lang-change"));
  }
}

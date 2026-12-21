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

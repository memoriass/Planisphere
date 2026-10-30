import en1 from "./en-1.json";
import en2 from "./en-2.json";
import en3 from "./en-3.json";
import en4 from "./en-4.json";
import en5 from "./en-5.json";
import en6 from "./en-6.json";
import en7 from "./en-7.json";
import en8 from "./en-8.json";
import en9 from "./en-9.json";
import en10 from "./en-10.json";
import en11 from "./en-11.json";
import en12 from "./en-12.json";
import en13 from "./en-13.json";
import en14 from "./en-14.json";
import zhTW1 from "./zh-TW-1.json";
import zhTW2 from "./zh-TW-2.json";
import zhTW3 from "./zh-TW-3.json";
import zhTW4 from "./zh-TW-4.json";
import zhTW5 from "./zh-TW-5.json";
import zhTW6 from "./zh-TW-6.json";
import zhTW7 from "./zh-TW-7.json";
import zhTW8 from "./zh-TW-8.json";
import zhTW9 from "./zh-TW-9.json";
import zhTW10 from "./zh-TW-10.json";
import zhTW11 from "./zh-TW-11.json";
import zhTW12 from "./zh-TW-12.json";
import zhTW13 from "./zh-TW-13.json";
import zhTW14 from "./zh-TW-14.json";
import type { InterfaceLocale } from "../hooks/interface-preferences";

const dictionaries: Record<InterfaceLocale, Record<string, string>> = {
  "zh-CN": {},
  "zh-TW": {...zhTW1, ...zhTW2, ...zhTW3, ...zhTW4, ...zhTW5, ...zhTW6, ...zhTW7, ...zhTW8, ...zhTW9, ...zhTW10, ...zhTW11, ...zhTW12, ...zhTW13, ...zhTW14},
  en: {...en1, ...en2, ...en3, ...en4, ...en5, ...en6, ...en7, ...en8, ...en9, ...en10, ...en11, ...en12, ...en13, ...en14},
};
let currentLocale: InterfaceLocale = "zh-CN";
let currentTimeZone = "Asia/Taipei";

export function setLocale(locale: InterfaceLocale, timeZone: string) {
  currentLocale = locale;
  currentTimeZone = timeZone;
}

export function formatInterfaceDate(value: string | Date): string {
  return new Intl.DateTimeFormat(currentLocale, {timeZone: currentTimeZone, dateStyle: "short", timeStyle: "short"})
    .format(typeof value === "string" ? new Date(value) : value);
}

export function formatInterfaceNumber(value: number): string {
  return new Intl.NumberFormat(currentLocale).format(value);
}

// Source text is the stable key, so form values and user-authored content stay untouched.
export function t(source: string): string {
  return dictionaries[currentLocale][source] || source;
}

export function tf(source: string, ...values: unknown[]): string {
  return t(source).replace(/\{(\d+)\}/g, (match, index: string) => {
    const position = Number(index);
    return position < values.length ? String(values[position] ?? "") : match;
  });
}

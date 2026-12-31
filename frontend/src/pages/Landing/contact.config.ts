import type { Language } from "../../locales/translations";

type Words = Record<Language, string>;

/**
 * Every contact detail of the landing page. ALL VALUES ARE PLACEHOLDERS: IMedora is a graduation-project demo.
 * To use real ones: replace them here and set `isDemo` to false, which removes the "demo" labels. A value that is
 * null has no link: its card or button stays visible but cannot be used.
 * The form sends nothing, whatever is set here: see contactForm.ts.
 */
export const contactConfig: {
  isDemo: boolean;
  address: Words;
  mapUrl: string;
  email: string;
  phone: { label: string; number: string | null };
  whatsappUrl: string | null;
  social: { name: string; url: string | null }[];
} = {
  isDemo: true,
  address: {
    ar: "١٢٣ شارع المثال، القاهرة، مصر",
    en: "123 Example Street, Cairo, Egypt",
  },
  // The city only: the street above does not exist.
  mapUrl: "https://www.google.com/maps/search/?api=1&query=Cairo%2C%20Egypt",
  email: "contact@imedora.example", // .example is reserved: it can never receive mail
  phone: { label: "+20 XX XXXX XXXX", number: null }, // number: digits for the tel: link, such as "+20…"
  whatsappUrl: null, // such as "https://wa.me/20…"
  social: [
    { name: "LinkedIn", url: null },
    { name: "Facebook", url: null },
  ],
};

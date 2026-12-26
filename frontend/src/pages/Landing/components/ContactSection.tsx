import { useRef, useState } from "react";
import type { FormEvent, ReactNode } from "react";
import {
  CircleAlert,
  CircleCheck,
  ExternalLink,
  Info,
  LoaderCircle,
  Mail,
  MapPin,
  MessageCircle,
  Phone,
  Send,
} from "lucide-react";
import Reveal from "./Reveal";
import { contactConfig as contact } from "../contact.config";
import { contactFields, emptyMessage, maxLength, submitContact, validateContact } from "../contactForm";
import type { ContactErrors, ContactField } from "../contactForm";
import type { Language } from "../../../locales/translations";

const words = {
  ar: {
    eyebrow: "تواصل معنا",
    title: "عندك سؤال عن IMedora؟",
    intro: "اختر وسيلة التواصل المناسبة لك، أو اكتب رسالتك في النموذج.",
    demoNotice: "نسخة تجريبية لمشروع تخرج: كل بيانات التواصل هنا أمثلة وليست حقيقية.",
    demo: "بيانات تجريبية",
    location: "الموقع",
    email: "البريد الإلكتروني",
    phone: "الهاتف",
    whatsapp: "واتساب",
    openMap: "افتح القاهرة في خرائط Google",
    newTab: "(يفتح في تبويب جديد)",
    phoneNote: "رقم توضيحي، غير قابل للاتصال",
    emailNote: "عنوان توضيحي لا يستقبل رسائل",
    whatsappAction: "ابدأ محادثة",
    unavailable: "غير متاح حاليًا",
    mapAlt: "رسم توضيحي لخريطة عليها علامة موقع، وليس مكانًا حقيقيًا",
    mapNote: "رسم توضيحي – العنوان غير حقيقي",
    social: "تابعنا",
    soon: "قريبًا",
    formTitle: "أرسل لنا رسالة",
    formNotice: "النموذج تجريبي: لن يتم إرسال رسالتك أو حفظها.",
    fields: { name: "الاسم بالكامل", email: "البريد الإلكتروني", subject: "الموضوع", message: "الرسالة" },
    required: {
      name: "اكتب اسمك بالكامل.",
      email: "اكتب بريدك الإلكتروني.",
      subject: "اكتب موضوع الرسالة.",
      message: "اكتب رسالتك.",
    },
    invalidEmail: "اكتب بريدًا إلكترونيًا صحيحًا، مثل name@example.com.",
    allRequired: "كل الحقول مطلوبة.",
    submit: "إرسال (تجريبي)",
    submitReal: "إرسال",
    sending: "جارٍ المعالجة…",
    demoDone: "بيانات النموذج صحيحة. هذه نسخة تجريبية، لذلك لم يتم إرسال رسالتك أو حفظها.",
    delivered: "تم إرسال رسالتك.",
    failed: "تعذر إتمام الطلب ولم يتم إرسال رسالتك. ما كتبته ما زال موجودًا، حاول مرة أخرى.",
  },
  en: {
    eyebrow: "Contact Us",
    title: "Have a question about IMedora?",
    intro: "Choose the contact option that suits you, or write your message in the form.",
    demoNotice: "Graduation-project demo: all contact details here are examples, not real ones.",
    demo: "Demo",
    location: "Location",
    email: "Email",
    phone: "Phone",
    whatsapp: "WhatsApp",
    openMap: "Open Cairo in Google Maps",
    newTab: "(opens in a new tab)",
    phoneNote: "Placeholder number, cannot be called",
    emailNote: "Placeholder address, receives no mail",
    whatsappAction: "Start a chat",
    unavailable: "Not available yet",
    mapAlt: "Illustration of a map with a location pin, not a real place",
    mapNote: "Illustration – fictional address",
    social: "Follow us",
    soon: "Coming soon",
    formTitle: "Send us a message",
    formNotice: "This form is a demo: your message will not be sent or saved.",
    fields: { name: "Full name", email: "Email address", subject: "Subject", message: "Message" },
    required: {
      name: "Enter your full name.",
      email: "Enter your email address.",
      subject: "Enter a subject.",
      message: "Enter your message.",
    },
    invalidEmail: "Enter a valid email address, such as name@example.com.",
    allRequired: "All fields are required.",
    submit: "Submit (demo)",
    submitReal: "Send message",
    sending: "Processing…",
    demoDone: "The form is filled in correctly. This is a demo, so your message was not sent or saved.",
    delivered: "Your message was sent.",
    failed: "The request could not be completed and your message was not sent. Your text is still here, so you can try again.",
  },
};

const autoComplete: Partial<Record<ContactField, string>> = { name: "name", email: "email" };

function ContactCard({ icon, title, demo, children }: {
  icon: ReactNode;
  title: string;
  demo: string;
  children: ReactNode;
}) {
  return (
    <li className="im-contact-card">
      <span className="im-contact-icon" aria-hidden="true">{icon}</span>
      <div className="im-contact-card-body">
        <h3>
          {title}
          {contact.isDemo && <span className="im-contact-badge">{demo}</span>}
        </h3>
        {children}
      </div>
    </li>
  );
}

/** Drawn here: the web server's security policy allows no embedded map, and nothing is requested from Google. */
function MapIllustration({ label }: { label: string }) {
  return (
    <svg viewBox="0 0 640 220" preserveAspectRatio="xMidYMid slice" role="img" aria-label={label}>
      <rect width="640" height="220" fill="#e8f4f2" />
      <g fill="#d3ebe4">
        <rect x="36" y="24" width="120" height="58" rx="10" />
        <rect x="404" y="132" width="92" height="62" rx="10" />
      </g>
      <path d="M232 -10C206 60 262 120 228 230" fill="none" stroke="#b9dcec" strokeWidth="38" />
      <g fill="none" stroke="#fff" strokeWidth="11" strokeLinecap="round">
        <path d="M-10 104H650M320 -10V230M530 -10L470 230M-10 190L200 130M90 -10V230" />
      </g>
      <g fill="none" stroke="#fff" strokeWidth="5">
        <path d="M320 52H650M320 160H480M390 -10V104M-10 52H200M580 104V230" />
      </g>
      <ellipse cx="320" cy="124" rx="17" ry="5" fill="#173b50" opacity=".2" />
      <path d="M320 122C300 96 290 84 290 68a30 30 0 0 1 60 0c0 16-10 28-30 54Z" fill="#c77d91" />
      <circle cx="320" cy="68" r="11" fill="#fff" />
    </svg>
  );
}

function ContactForm({ language }: { language: Language }) {
  const t = words[language];
  const form = useRef<HTMLFormElement>(null);
  const [message, setMessage] = useState(emptyMessage);
  const [errors, setErrors] = useState<ContactErrors>({});
  const [status, setStatus] = useState<"idle" | "sending" | "demo" | "delivered" | "failed">("idle");
  const sending = status === "sending";

  const change = (field: ContactField, value: string) => {
    const next = { ...message, [field]: value };
    setMessage(next);
    // A field that was marked is checked again while it is corrected; the others wait for the button.
    if (errors[field]) setErrors({ ...errors, [field]: validateContact(next)[field] });
    if (status !== "idle") setStatus("idle");
  };

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (sending) return;
    const found = validateContact(message);
    setErrors(found);
    const first = contactFields.find((field) => found[field]);
    if (first) {
      setStatus("idle");
      form.current?.querySelector<HTMLElement>(`[name="${first}"]`)?.focus();
      return;
    }
    setStatus("sending");
    try {
      const { delivered } = await submitContact(message);
      setMessage(emptyMessage);
      setStatus(delivered ? "delivered" : "demo");
    } catch {
      setStatus("failed");
    }
  };

  return (
    <form ref={form} className="im-contact-form" noValidate onSubmit={submit} aria-labelledby="im-contact-form-title" aria-busy={sending}>
      <h3 id="im-contact-form-title">{t.formTitle}</h3>
      <p className="im-contact-notice">
        <Info size={16} aria-hidden="true" />
        <span>{t.formNotice}</span>
      </p>
      <p className="im-contact-hint">{t.allRequired}</p>

      {contactFields.map((field) => {
        const id = `im-contact-${field}`;
        const error = errors[field];
        const shared = {
          id,
          name: field,
          value: message[field],
          maxLength: maxLength[field],
          required: true,
          readOnly: sending,
          "aria-invalid": Boolean(error),
          "aria-describedby": error ? `${id}-error` : undefined,
        };
        return (
          <div className={`im-contact-field im-contact-field-${field}`} key={field}>
            <label htmlFor={id}>{t.fields[field]}</label>
            {field === "message" ? (
              <textarea {...shared} rows={5} dir="auto" onChange={(event) => change(field, event.target.value)} />
            ) : (
              <input
                {...shared}
                type={field === "email" ? "email" : "text"}
                dir={field === "email" ? "ltr" : "auto"}
                autoComplete={autoComplete[field] ?? "off"}
                onChange={(event) => change(field, event.target.value)}
              />
            )}
            {error && (
              <p className="im-contact-error" id={`${id}-error`}>
                <CircleAlert size={14} aria-hidden="true" />
                {error === "email" ? t.invalidEmail : t.required[field]}
              </p>
            )}
          </div>
        );
      })}

      {/* Not `disabled` while it works: the keyboard focus would be lost. */}
      <button type="submit" className="btn im-contact-submit" aria-disabled={sending}>
        {sending ? <LoaderCircle className="im-contact-spinner" size={18} aria-hidden="true" /> : <Send size={18} aria-hidden="true" />}
        {sending ? t.sending : contact.isDemo ? t.submit : t.submitReal}
      </button>

      <div role="status">
        {(status === "demo" || status === "delivered") && (
          <p className="im-contact-result is-success">
            <CircleCheck size={18} aria-hidden="true" />
            <span>{status === "delivered" ? t.delivered : t.demoDone}</span>
          </p>
        )}
      </div>
      <div role="alert">
        {status === "failed" && (
          <p className="im-contact-result is-error">
            <CircleAlert size={18} aria-hidden="true" />
            <span>{t.failed}</span>
          </p>
        )}
      </div>
    </form>
  );
}

export default function ContactSection({ language }: { language: Language }) {
  const ar = language === "ar";
  const t = words[language];

  return (
    <section className="im-contact" id="contact" dir={ar ? "rtl" : "ltr"} aria-labelledby="im-contact-title">
      <div className="im-contact-container">
        <Reveal className="im-contact-heading">
          <span className="im-contact-eyebrow">{t.eyebrow}</span>
          <h2 id="im-contact-title">{t.title}</h2>
          <p>{t.intro}</p>
          {contact.isDemo && <p className="im-contact-demo">{t.demoNotice}</p>}
        </Reveal>

        <div className="im-contact-grid">
          <Reveal className="im-contact-info">
            <ul className="im-contact-cards">
              <ContactCard icon={<MapPin size={20} />} title={t.location} demo={t.demo}>
                <p>{contact.address[language]}</p>
              </ContactCard>

              <ContactCard icon={<Mail size={20} />} title={t.email} demo={t.demo}>
                <a className="im-contact-link" href={`mailto:${contact.email}`} dir="ltr">{contact.email}</a>
                {contact.isDemo && <small>{t.emailNote}</small>}
              </ContactCard>

              <ContactCard icon={<Phone size={20} />} title={t.phone} demo={t.demo}>
                {contact.phone.number
                  ? <a className="im-contact-link" href={`tel:${contact.phone.number}`} dir="ltr">{contact.phone.label}</a>
                  : <p><bdi dir="ltr">{contact.phone.label}</bdi></p>}
                {contact.isDemo && <small>{t.phoneNote}</small>}
              </ContactCard>

              <ContactCard icon={<MessageCircle size={20} />} title={t.whatsapp} demo={t.demo}>
                {contact.whatsappUrl ? (
                  <a className="im-contact-link" href={contact.whatsappUrl} target="_blank" rel="noopener noreferrer">
                    {t.whatsappAction} <span className="im-contact-sr">{t.newTab}</span>
                  </a>
                ) : (
                  <button type="button" className="im-contact-off" disabled>
                    {t.whatsappAction} – {t.unavailable}
                  </button>
                )}
              </ContactCard>
            </ul>

            <div className="im-contact-map">
              <MapIllustration label={t.mapAlt} />
              <div className="im-contact-map-bar">
                {contact.isDemo && <span>{t.mapNote}</span>}
                <a className="im-contact-link" href={contact.mapUrl} target="_blank" rel="noopener noreferrer">
                  {t.openMap} <span className="im-contact-sr">{t.newTab}</span>
                  <ExternalLink size={16} aria-hidden="true" />
                </a>
              </div>
            </div>

            <div className="im-contact-social">
              <h3>{t.social}</h3>
              {contact.social.map(({ name, url }) => url ? (
                <a key={name} className="im-contact-chip" href={url} target="_blank" rel="noopener noreferrer">
                  {name} <span className="im-contact-sr">{t.newTab}</span>
                </a>
              ) : (
                <button key={name} type="button" className="im-contact-off" disabled>{name} – {t.soon}</button>
              ))}
            </div>
          </Reveal>

          <Reveal className="im-contact-form-side" delay={70}>
            <ContactForm language={language} />
          </Reveal>
        </div>
      </div>
    </section>
  );
}

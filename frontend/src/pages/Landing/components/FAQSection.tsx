import { useState } from "react";
import Reveal from "./Reveal";
import { landingText } from "../../../locales/landing";
import type { Language } from "../../../locales/translations";

export default function FAQSection({ language }: { language: Language }) {
  const [openIndex, setOpenIndex] = useState<number | null>(0);
  const ar = language === "ar";
  const t = landingText[language].faq;

  return (
    <section className="im-faq" id="faq" dir={ar ? "rtl" : "ltr"}>
      <div className="im-faq-container">
        <Reveal>
          <div className="im-faq-heading">
            <span className="im-faq-eyebrow">{t.eyebrow}</span>
            <h2>{t.title}</h2>
            <p>{t.intro}</p>
          </div>
        </Reveal>

        <div className="im-faq-list">
          {t.items.map((item, index) => {
            const isOpen = openIndex === index;
            const answerId = `im-faq-answer-${index}`;

            return (
              <Reveal key={item.question}>
                <div className={`im-faq-item ${isOpen ? "is-open" : ""}`}>
                  <button
                    type="button"
                    className="im-faq-question"
                    aria-expanded={isOpen}
                    aria-controls={answerId}
                    onClick={() => setOpenIndex(isOpen ? null : index)}
                  >
                    <span>{item.question}</span>
                    <span className="im-faq-toggle" aria-hidden="true">
                      {isOpen ? "−" : "+"}
                    </span>
                  </button>

                  {isOpen && (
                    <div className="im-faq-answer" id={answerId}>
                      <p>{item.answer}</p>
                    </div>
                  )}
                </div>
              </Reveal>
            );
          })}
        </div>
      </div>
    </section>
  );
}

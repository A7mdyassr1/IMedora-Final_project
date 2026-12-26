import { useState } from "react";
import Reveal from "./Reveal";
import type { Language } from "../../../locales/translations";

const questions = {
  ar: [
    {
      question: "ما هو نظام IMedora؟",
      answer: "IMedora نظام لإدارة دورة حياة الأجهزة الطبية داخل المستشفيات، يجمع بيانات الأجهزة وسجلات الصيانة والمخزون والجودة في مكان منظم.",
    },
    {
      question: "مين يقدر يستخدم IMedora؟",
      answer: "النظام مصمم لمهندسي الأجهزة الطبية والفنيين وفرق الصيانة ومديري الهندسة الطبية والمسؤولين المصرح لهم داخل المؤسسة.",
    },
    {
      question: "هل IMedora مناسب لمستشفى واحدة؟",
      answer: "نعم، يمكن إعداد النظام لخدمة مستشفى أو مؤسسة صحية، مع تنظيم الأقسام والمواقع والأجهزة وفقًا لهيكل المؤسسة.",
    },
    {
      question: "هل أقدر أتابع الصيانة وقطع الغيار مع بعض؟",
      answer: "نعم، يتيح النظام تنظيم طلبات الصيانة وسجلات العمل وقطع الغيار المستخدمة، وربطها ببيانات الأجهزة لتسهيل المتابعة.",
    },
    {
      question: "هل كل المستخدمين يقدروا يشوفوا نفس البيانات؟",
      answer: "يُفترض أن يختلف الوصول إلى البيانات والوظائف حسب دور المستخدم والصلاحيات الممنوحة له.",
    },
    {
      question: "هل النظام بيشتغل أونلاين فقط؟",
      answer: "IMedora مصمم لدعم النشر داخل المؤسسة أو على بيئة سحابية خاصة، حسب إعدادات النشر المعتمدة.",
    },
  ],
  en: [
    {
      question: "What is IMedora?",
      answer: "IMedora is a medical device lifecycle management system for hospitals. It brings device data, maintenance records, inventory, and quality information together in one organized place.",
    },
    {
      question: "Who can use IMedora?",
      answer: "The system is designed for biomedical engineers, technicians, maintenance teams, biomedical engineering managers, and authorized personnel within the organization.",
    },
    {
      question: "Is IMedora suitable for a single hospital?",
      answer: "Yes. The system can be configured for a hospital or healthcare organization, with departments, locations, and devices organized according to its structure.",
    },
    {
      question: "Can I track maintenance and spare parts together?",
      answer: "Yes. The system helps organize maintenance requests, work records, and used spare parts, linking them to device information for easier tracking.",
    },
    {
      question: "Can all users access the same data?",
      answer: "Access to data and functions is intended to vary according to each user's role and assigned permissions.",
    },
    {
      question: "Does the system work online only?",
      answer: "IMedora is designed to support on-premises deployment or a private cloud environment, depending on the selected deployment configuration.",
    },
  ],
};

export default function FAQSection({ language }: { language: Language }) {
  const [openIndex, setOpenIndex] = useState<number | null>(0);
  const ar = language === "ar";
  const items = ar ? questions.ar : questions.en;

  return (
    <section className="im-faq" id="faq" dir={ar ? "rtl" : "ltr"}>
      <div className="im-faq-container">
        <Reveal>
          <div className="im-faq-heading">
            <span className="im-faq-eyebrow">
              {ar ? "الأسئلة الشائعة" : "Frequently Asked Questions"}
            </span>
            <h2>
              {ar
                ? "كل اللي محتاج تعرفه عن IMedora."
                : "Everything you need to know about IMedora."}
            </h2>
            <p>
              {ar
                ? "إجابات واضحة تساعدك تفهم النظام وإزاي ممكن يناسب شغلك."
                : "Clear answers to help you understand the system and how it can fit your workflow."}
            </p>
          </div>
        </Reveal>

        <div className="im-faq-list">
          {items.map((item, index) => {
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

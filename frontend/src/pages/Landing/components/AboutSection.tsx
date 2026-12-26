import Reveal from "./Reveal";
import type { Language } from "../../../locales/translations";

function DeviceStoryIllustration() {
  return (
    <svg
      viewBox="0 0 320 280"
      className="about-illustration"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      role="img"
      aria-label="Medical device connected to its records"
    >
      <rect x="28" y="22" width="264" height="236" rx="28" fill="#E8F8F6" />
      <circle cx="252" cy="58" r="20" fill="#D2F0EA" />
      <circle cx="65" cy="218" r="15" fill="#D2F0EA" />
      <rect x="90" y="48" width="140" height="100" rx="12" fill="white" stroke="#149978" strokeWidth="2" />
      <rect x="101" y="59" width="118" height="77" rx="6" fill="#F4FBFA" />
      <path d="M108 99 H124 L132 82 L144 117 L155 91 L165 99 H183 L190 88 L201 99 H212" stroke="#149978" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round" />
      <path d="M160 148 V163 M130 163 H190" stroke="#173B50" strokeWidth="3" strokeLinecap="round" />
      <rect x="70" y="170" width="112" height="55" rx="12" fill="white" stroke="#DDEBE9" strokeWidth="2" />
      <circle cx="91" cy="189" r="7" fill="#5BD6C4" />
      <path d="M105 188 H164 M84 207 H158" stroke="#9CBAB5" strokeWidth="4" strokeLinecap="round" />
      <rect x="177" y="181" width="85" height="49" rx="12" fill="white" stroke="#DDEBE9" strokeWidth="2" />
      <path d="M190 205 L200 215 L218 195" stroke="#149978" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round" />
      <path d="M182 196 H190 M218 205 H246" stroke="#9CBAB5" strokeWidth="3" strokeLinecap="round" />
      <path d="M160 163 V179 H177" stroke="#5BD6C4" strokeWidth="2.5" strokeDasharray="4 5" strokeLinecap="round" />
      <circle cx="245" cy="145" r="17" fill="#149978" />
      <path d="M237 145 L243 151 L254 138" stroke="white" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

export default function AboutSection({ language }: { language: Language }) {
  const ar = language === "ar";

  return (
    <section className="about-section" id="about" dir={ar ? "rtl" : "ltr"}>
      <div className="about-container">
        <Reveal className="about-copy">
          <span className="about-eyebrow">
            {ar ? "حكاية IMedora" : "The IMedora Story"}
          </span>

          <h2 className="about-title">
            {ar ? (
              <>
                الجهاز الطبي مش مجرد رقم في سجل.
                <span>دي رحلة لازم تفاصيلها تفضل مترابطة.</span>
              </>
            ) : (
              <>
                A medical device is more than a record number.
                <span>It's a journey that deserves connected details.</span>
              </>
            )}
          </h2>

          <p className="about-description">
            {ar
              ? "من أول ما الجهاز يدخل المستشفى، لحد التشغيل والصيانة والفحص، كل مرحلة بتضيف معلومة مهمة. IMedora بتجمع الرحلة دي في مكان واحد، علشان فريق الهندسة الطبية يشوف الصورة كاملة، ويتابع التفاصيل، وياخد قراراته بثقة أكبر."
              : "From the moment a device enters the hospital through operation, maintenance, and inspection, every stage adds important information. IMedora brings this journey together in one place, helping biomedical engineering teams see the full picture, track details, and make more informed decisions."}
          </p>

          <div className="about-points">
            <Reveal className="about-point" delay={100}>
              <span className="about-point-mark">01</span>
              <div>
                <h3>{ar ? "كل تفصيلة ليها قيمة" : "Every Detail Matters"}</h3>
                <p>
                  {ar
                    ? "سجل أوضح لتاريخ الجهاز وصيانته والفحوصات اللي مرّ بيها."
                    : "A clearer record of the device history, maintenance, and inspections."}
                </p>
              </div>
            </Reveal>

            <Reveal className="about-point" delay={220}>
              <span className="about-point-mark">02</span>
              <div>
                <h3>{ar ? "كل المعلومة في مكانها" : "All Information, Connected"}</h3>
                <p>
                  {ar
                    ? "ربط بيانات الأجهزة بالصيانة والتذاكر وقطع الغيار بدل تشتتها."
                    : "Connect device data with maintenance, tickets, and spare parts instead of scattered records."}
                </p>
              </div>
            </Reveal>
          </div>
        </Reveal>

        <Reveal className="about-visual" delay={150}>
          <DeviceStoryIllustration />
          <div className="about-visual-note">
            <span className="about-note-dot" />
            <span>
              {ar
                ? "كل جهاز له رحلة. خلّي تفاصيلها مترابطة."
                : "Every device has a journey. Keep its details connected."}
            </span>
          </div>
        </Reveal>
      </div>
    </section>
  );
}

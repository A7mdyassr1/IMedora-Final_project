import Reveal from "./Reveal";
import { landingText } from "../../../locales/landing";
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
  const t = landingText[language].about;

  return (
    <section className="about-section" id="about" dir={ar ? "rtl" : "ltr"}>
      <div className="about-container">
        <Reveal className="about-copy">
          <span className="about-eyebrow">{t.eyebrow}</span>

          <h2 className="about-title">
            {t.title}
            <span>{t.titleAccent}</span>
          </h2>

          <p className="about-description">{t.description}</p>

          <div className="about-points">
            <Reveal className="about-point" delay={100}>
              <span className="about-point-mark">01</span>
              <div>
                <h3>{t.pointOne}</h3>
                <p>{t.pointOneNote}</p>
              </div>
            </Reveal>

            <Reveal className="about-point" delay={220}>
              <span className="about-point-mark">02</span>
              <div>
                <h3>{t.pointTwo}</h3>
                <p>{t.pointTwoNote}</p>
              </div>
            </Reveal>
          </div>
        </Reveal>

        <Reveal className="about-visual" delay={150}>
          <DeviceStoryIllustration />
          <div className="about-visual-note">
            <span className="about-note-dot" />
            <span>{t.note}</span>
          </div>
        </Reveal>
      </div>
    </section>
  );
}

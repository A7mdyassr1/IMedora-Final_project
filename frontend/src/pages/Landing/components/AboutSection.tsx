import Reveal from "./Reveal";
import { landingText } from "../../../locales/landing";
import type { Language } from "../../../locales/translations";
import aboutImage from "../assets/imedora-about.webp";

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
          <img
            src={aboutImage}
            className="about-illustration"
            width={1200}
            height={1050}
            loading="lazy"
            decoding="async"
            alt={t.imageAlt}
          />
          <div className="about-visual-note">
            <span className="about-note-dot" />
            <span>{t.note}</span>
          </div>
        </Reveal>
      </div>
    </section>
  );
}

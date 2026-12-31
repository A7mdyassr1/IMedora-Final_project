import { useState } from "react";
import { landingText } from "../../../locales/landing";
import type { Language } from "../../../locales/translations";
import imedoraSymbol from "../assets/imedora-symbol.png";

export default function Footer({ language }: { language: Language }) {
  const [year] = useState(() => new Date().getFullYear());
  const ar = language === "ar";
  const t = landingText[language].footer;

  return (
    <footer className="im-footer" dir={ar ? "rtl" : "ltr"}>
      <div className="im-footer-container">

        <div className="im-footer-main">

          {/* Brand */}
          <div className="im-footer-brand">
            <a href="#home" className="im-footer-logo" aria-label="IMedora">
  <span className="im-footer-logo-box">
    <img
      src={imedoraSymbol}
      alt="IMedora"
      className="im-footer-logo-mark"
    />
  </span>
  <span className="im-footer-logo-text">IMedora</span>
</a>

            <p>{t.intro}</p>

            <span className="im-footer-tagline">
              Where Technology Meets Healthcare
            </span>
          </div>

          {/* Explore */}
          <div className="im-footer-links">
            <h3>{t.explore}</h3>
            <a href="#home">{t.home}</a>
            <a href="#about">{t.about}</a>
            <a href="#features">{t.features}</a>
          </div>

          {/* Quick links */}
          <div className="im-footer-links">
            <h3>{t.quickLinks}</h3>
            <a href="#faq">{t.faq}</a>
            <a href="#contact">{t.contact}</a>
          </div>

        </div>

        <div className="im-footer-divider">
          <span />
        </div>

        <div className="im-footer-bottom">
          <p>
            © {year} IMedora.{" "}
            {t.rights}
          </p>

          <a href="#home" className="im-footer-back-top">
            {t.backToTop}
            <span aria-hidden="true">↑</span>
          </a>
        </div>

      </div>
    </footer>
  );
}

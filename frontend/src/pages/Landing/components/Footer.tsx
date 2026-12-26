import { useState } from "react";
import type { Language } from "../../../locales/translations";
import imedoraSymbol from "../assets/imedora-symbol.png";

export default function Footer({ language }: { language: Language }) {
  const [year] = useState(() => new Date().getFullYear());
  const ar = language === "ar";

  return (
    <footer className="im-footer" id="contact" dir={ar ? "rtl" : "ltr"}>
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

            <p>
              {ar
                ? "إدارة أكثر تنظيمًا للأجهزة الطبية، والصيانة، والجودة داخل مؤسستك."
                : "A more organized approach to medical equipment, maintenance, and quality management within your organization."}
            </p>

            <span className="im-footer-tagline">
              Where Technology Meets Healthcare
            </span>
          </div>

          {/* Explore */}
          <div className="im-footer-links">
            <h3>{ar ? "استكشف النظام" : "Explore"}</h3>
            <a href="#home">{ar ? "الرئيسية" : "Home"}</a>
            <a href="#about">{ar ? "عن IMedora" : "About IMedora"}</a>
            <a href="#features">{ar ? "إمكانيات النظام" : "Features"}</a>
          </div>

          {/* Quick links */}
          <div className="im-footer-links">
            <h3>{ar ? "روابط مهمة" : "Quick Links"}</h3>
            <a href="#faq">{ar ? "الأسئلة الشائعة" : "FAQ"}</a>
            <a href="#contact">{ar ? "تواصل معنا" : "Contact Us"}</a>
          </div>

        </div>

        <div className="im-footer-divider">
          <span />
        </div>

        <div className="im-footer-bottom">
          <p>
            © {year} IMedora.{" "}
            {ar ? "جميع الحقوق محفوظة." : "All rights reserved."}
          </p>

          <a href="#home" className="im-footer-back-top">
            {ar ? "العودة للأعلى" : "Back to top"}
            <span aria-hidden="true">↑</span>
          </a>
        </div>

      </div>
    </footer>
  );
}

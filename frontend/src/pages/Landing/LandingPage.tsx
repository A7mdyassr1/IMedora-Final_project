import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  LucideProvider,
  Menu,
  X,
  ArrowUpLeft,
  ArrowUpRight,
  ShieldCheck,
  Wrench,
  ClipboardCheck,
  Languages,
  LogIn,
} from "lucide-react";

import logo from "./assets/imedora-logo-horizontal.png";
import heroImage from "./assets/imedora-hero-new.webp";
import Reveal from "./components/Reveal";
import AboutSection from "./components/AboutSection";
import FeaturesSection from "./components/FeaturesSection";
import FAQSection from "./components/FAQSection";
import ContactSection from "./components/ContactSection";
import Footer from "./components/Footer";
import { useLanguage } from "../../locales/languageStore";
import type { Language } from "../../locales/translations";
import "./LandingPage.css";

/** The public page at `/`. Its styles are limited to `.imedora-landing`; the language is the application's own. */
export default function LandingPage() {
  const { language, setLanguage } = useLanguage();

  const [activeLink, setActiveLink] = useState("#home");
  const [menuOpen, setMenuOpen] = useState(false);

  const isArabic = language === "ar";
  const DirectionArrow = isArabic ? ArrowUpLeft : ArrowUpRight;

  useEffect(() => {
    // The page is loaded on demand, so the browser looked for the section of the address (/#faq) before it existed.
    const section = window.location.hash.slice(1);
    if (section) document.getElementById(section)?.scrollIntoView();
    // The next page starts at its top, wherever this one was scrolled to.
    return () => window.scrollTo({ top: 0, behavior: "instant" });
  }, []);

  const navItems = isArabic
    ? [
        { label: "الرئيسية", href: "#home" },
        { label: "من نحن", href: "#about" },
        { label: "إمكانيات النظام", href: "#features" },
        { label: "كيف تستفيد من IMedora؟", href: "#features" },
        { label: "الأسئلة الشائعة", href: "#faq" },
        { label: "تواصل معنا", href: "#contact" },
      ]
    : [
        { label: "Home", href: "#home" },
        { label: "About Us", href: "#about" },
        { label: "Features", href: "#features" },
        { label: "Why IMedora?", href: "#features" },
        { label: "FAQ", href: "#faq" },
        { label: "Contact Us", href: "#contact" },
      ];

  const navigate = (href: string) => {
    setActiveLink(href);
    setMenuOpen(false);
  };

  return (
    // The original line weight of the icons, not the application's.
    <LucideProvider strokeWidth={2} absoluteStrokeWidth={false}>
    <div className="imedora-landing">
    <div
      className={`page-shell ${isArabic ? "lang-ar" : "lang-en"}`}
      id="home"
      dir={isArabic ? "rtl" : "ltr"}
    >
      <header className="site-header">
        <div className="navbar">
          <a
            className="brand"
            href="#home"
            onClick={() => navigate("#home")}
            aria-label="IMedora"
          >
            <img className="brand-logo" src={logo} alt="IMedora" />
          </a>

          <nav
            className={`nav-links ${menuOpen ? "nav-links-open" : ""}`}
            aria-label={isArabic ? "القائمة الرئيسية" : "Main navigation"}
          >
            {navItems.map((item) => (
              <a
                key={item.label}
                href={item.href}
                className={`nav-link ${
                  activeLink === item.href ? "nav-link-active" : ""
                }`}
                onClick={() => navigate(item.href)}
              >
                {item.label}
              </a>
            ))}

            <Link className="mobile-login-link" to="/login">
              {isArabic ? "تسجيل الدخول" : "Login"}
              <DirectionArrow size={16} />
            </Link>
          </nav>

          <div className="navbar-actions">
            <label className="landing-language">
              <Languages size={16} />
              <select
                aria-label={isArabic ? "اختيار اللغة" : "Choose language"}
                value={language}
                onChange={(event) =>
                  setLanguage(event.target.value as Language)
                }
              >
                <option value="ar">العربية</option>
                <option value="en">English</option>
              </select>
            </label>

            <Link className="login-button" to="/login">
              <LogIn size={16} />
              <span>{isArabic ? "تسجيل الدخول" : "Login"}</span>
            </Link>
          </div>

          <button
            className="menu-toggle"
            type="button"
            aria-label={
              menuOpen
                ? isArabic ? "إغلاق القائمة" : "Close menu"
                : isArabic ? "فتح القائمة" : "Open menu"
            }
            aria-expanded={menuOpen}
            onClick={() => setMenuOpen((previous) => !previous)}
          >
            {menuOpen ? <X size={24} /> : <Menu size={24} />}
          </button>
        </div>
      </header>

      <main className="hero-section">
        <Reveal className="hero-copy">
          <div dir={isArabic ? "rtl" : "ltr"}>
            <span className="hero-eyebrow">
              {isArabic
                ? "من أول يوم للجهاز… لكل مرحلة في رحلته"
                : "From day one… through every stage of a device's journey"}
            </span>

            <h1>
              {isArabic ? (
                <>
                  كل جهاز طبي له قصة.
                  <span>وكل تفصيلة فيها بتفرق.</span>
                </>
              ) : (
                <>
                  Every medical device has a story.
                  <span>Every detail makes a difference.</span>
                </>
              )}
            </h1>

            <p className="hero-intro">
              {isArabic
                ? "من لحظة دخول الجهاز للمستشفى، مرورًا بالتشغيل والصيانة والأعطال، لحد ما نحتاج نراجع تاريخه بالكامل… كل معلومة جزء من الصورة الكبيرة."
                : "From the moment a device enters the hospital, through operation, maintenance, and breakdowns, to reviewing its complete history… every detail is part of the bigger picture."}
            </p>

            <p className="hero-description">
              {isArabic
                ? "هنا بييجي دور IMedora؛ نظام بيربط بيانات الأجهزة بسجلات الصيانة والتذاكر الفنية وقطع الغيار والجودة والمخاطر، علشان كل التفاصيل تبقى واضحة ومترابطة في مكان واحد."
                : "That's where IMedora comes in. It connects device data with maintenance records, technical tickets, spare parts, quality, and risk assessments, bringing every detail together in one organized place."}
            </p>

            <div className="hero-actions">
              <a className="btn hero-primary-button" href="#features">
                {isArabic ? "اكتشف إمكانيات النظام" : "Explore Features"}
                <DirectionArrow size={18} />
              </a>

              <a className="btn hero-secondary-button" href="#features">
                {isArabic ? "شاهد كيف يعمل IMedora" : "See How IMedora Works"}
                <DirectionArrow size={18} />
              </a>
            </div>
          </div>
        </Reveal>

        <div className="hero-visual">
          <div className="hero-3d-scene">
            <img
              src={heroImage}
              alt="IMedora - Connected Medical Equipment"
              className="hero-image"
            />
            <div className="hero-floating-ui" />
          </div>

          <a className="floating-card floating-card-top" href="#features">
            <span className="floating-card-icon">
              <ShieldCheck size={20} />
            </span>
            <span className="floating-card-content">
              <strong>
                {isArabic ? "سجل الجهاز الطبي" : "Medical Device Records"}
              </strong>
              <small>
                {isArabic
                  ? "كل بيانات الجهاز في مكان واحد"
                  : "All device data in one place"}
              </small>
            </span>
          </a>

          <a className="floating-card floating-card-middle" href="#features">
            <span className="floating-card-icon">
              <Wrench size={20} />
            </span>
            <span className="floating-card-content">
              <strong>{isArabic ? "الصيانة والأعطال" : "Maintenance & Repairs"}</strong>
              <small>
                {isArabic
                  ? "متابعة حالة الأجهزة"
                  : "Track device status"}
              </small>
            </span>
          </a>

          <a className="floating-card floating-card-bottom" href="#features">
            <span className="floating-card-icon">
              <ClipboardCheck size={20} />
            </span>
            <span className="floating-card-content">
              <strong>{isArabic ? "الجودة والمخاطر" : "Quality & Risk"}</strong>
              <small>
                {isArabic
                  ? "متابعة وتوثيق الإجراءات"
                  : "Track and document procedures"}
              </small>
            </span>
          </a>
        </div>
      </main>

      <AboutSection language={language} />
      <FeaturesSection language={language} />
      <FAQSection language={language} />
      <ContactSection language={language} />
      <Footer language={language} />

      <footer className="demo-footer">
        <span>IMedora</span>
        <span>
          {isArabic
            ? "إدارة الأجهزة الطبية والهندسة الطبية"
            : "Medical Equipment & Biomedical Engineering Management"}
        </span>
      </footer>
    </div>
    </div>
    </LucideProvider>
  );
}

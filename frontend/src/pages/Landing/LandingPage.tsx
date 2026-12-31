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
  LogIn,
} from "lucide-react";

import logo from "./assets/imedora-logo-horizontal.png";
import heroImage from "./assets/imedora-hero-new.webp";
import LanguageSwitcher from "../../components/LanguageSwitcher";
import Reveal from "./components/Reveal";
import AboutSection from "./components/AboutSection";
import FeaturesSection from "./components/FeaturesSection";
import FAQSection from "./components/FAQSection";
import ContactSection from "./components/ContactSection";
import Footer from "./components/Footer";
import { landingText } from "../../locales/landing";
import { useLanguage } from "../../locales/languageStore";
import "./LandingPage.css";

/** The public page at `/`. Its styles are limited to `.imedora-landing`; the language is the application's own. */
export default function LandingPage() {
  const { language } = useLanguage();

  const [activeLink, setActiveLink] = useState("#home");
  const [menuOpen, setMenuOpen] = useState(false);

  const isArabic = language === "ar";
  const t = landingText[language];
  const DirectionArrow = isArabic ? ArrowUpLeft : ArrowUpRight;

  useEffect(() => {
    // The page is loaded on demand, so the browser looked for the section of the address (/#faq) before it existed.
    const section = window.location.hash.slice(1);
    if (section) document.getElementById(section)?.scrollIntoView();
    // The next page starts at its top, wherever this one was scrolled to.
    return () => window.scrollTo({ top: 0, behavior: "instant" });
  }, []);

  useEffect(() => {
    // The highlighted link follows the page: the last section whose top has passed the upper third of the window.
    const update = () => {
      const passed = ["about", "features", "faq", "contact"].filter((id) => {
        const section = document.getElementById(id);
        return section && section.getBoundingClientRect().top <= window.innerHeight / 3;
      });
      setActiveLink(`#${passed.at(-1) ?? "home"}`);
    };
    update();
    window.addEventListener("scroll", update, { passive: true });
    window.addEventListener("resize", update);
    return () => {
      window.removeEventListener("scroll", update);
      window.removeEventListener("resize", update);
    };
  }, []);

  const navItems = [
    { label: t.nav.home, href: "#home" },
    { label: t.nav.about, href: "#about" },
    { label: t.nav.features, href: "#features" },
    { label: t.nav.why, href: "#features" },
    { label: t.nav.faq, href: "#faq" },
    { label: t.nav.contact, href: "#contact" },
  ];

  const closeMenu = () => setMenuOpen(false);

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
            onClick={closeMenu}
            aria-label="IMedora"
          >
            <img className="brand-logo" src={logo} alt="IMedora" />
          </a>

          <nav
            className={`nav-links ${menuOpen ? "nav-links-open" : ""}`}
            aria-label={t.nav.label}
          >
            {navItems.map((item) => (
              <a
                key={item.label}
                href={item.href}
                className={`nav-link ${
                  activeLink === item.href ? "nav-link-active" : ""
                }`}
                onClick={closeMenu}
              >
                {item.label}
              </a>
            ))}

            <Link className="mobile-login-link" to="/login">
              {t.nav.login}
              <DirectionArrow size={16} />
            </Link>
          </nav>

          <div className="navbar-actions">
            <LanguageSwitcher />

            <Link className="login-button" to="/login">
              <LogIn size={16} />
              <span>{t.nav.login}</span>
            </Link>
          </div>

          <button
            className="menu-toggle"
            type="button"
            aria-label={menuOpen ? t.nav.closeMenu : t.nav.openMenu}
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
            <span className="hero-eyebrow">{t.hero.eyebrow}</span>

            <h1>
              {t.hero.title}
              <span>{t.hero.titleAccent}</span>
            </h1>

            <p className="hero-intro">{t.hero.intro}</p>

            <p className="hero-description">{t.hero.description}</p>

            <div className="hero-actions">
              <a className="btn hero-primary-button" href="#features">
                {t.hero.explore}
                <DirectionArrow size={18} />
              </a>

              <a className="btn hero-secondary-button" href="#features">
                {t.hero.howItWorks}
                <DirectionArrow size={18} />
              </a>
            </div>
          </div>
        </Reveal>

        <div className="hero-visual">
          <div className="hero-3d-scene">
            <img
              src={heroImage}
              alt={t.hero.imageAlt}
              className="hero-image"
            />
            <div className="hero-floating-ui" />
          </div>

          <a className="floating-card floating-card-top" href="#features">
            <span className="floating-card-icon">
              <ShieldCheck size={20} />
            </span>
            <span className="floating-card-content">
              <strong>{t.hero.cards.records}</strong>
              <small>{t.hero.cards.recordsNote}</small>
            </span>
          </a>

          <a className="floating-card floating-card-middle" href="#features">
            <span className="floating-card-icon">
              <Wrench size={20} />
            </span>
            <span className="floating-card-content">
              <strong>{t.hero.cards.maintenance}</strong>
              <small>{t.hero.cards.maintenanceNote}</small>
            </span>
          </a>

          <a className="floating-card floating-card-bottom" href="#features">
            <span className="floating-card-icon">
              <ClipboardCheck size={20} />
            </span>
            <span className="floating-card-content">
              <strong>{t.hero.cards.quality}</strong>
              <small>{t.hero.cards.qualityNote}</small>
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
        <span>{t.bottomLine}</span>
      </footer>
    </div>
    </div>
    </LucideProvider>
  );
}

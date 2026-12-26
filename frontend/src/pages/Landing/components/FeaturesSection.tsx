import Reveal from "./Reveal";
import { landingText, type LandingText } from "../../../locales/landing";
import type { Language } from "../../../locales/translations";

import aiAssistantImage from "../assets/ai.webp";
import deviceManagementImage from "../assets/device-management.webp";
import maintenanceImage from "../assets/maintenance.webp";
import inventoryImage from "../assets/inventory.webp";
import qualityRiskImage from "../assets/quality-risk-shield.webp";
import analyticsImage from "../assets/analytics-reports.webp";

const features: { id: keyof LandingText["features"]["items"]; number: string; className: string; visual: string; image: string }[] = [
  {
    id: "ai",
    number: "01",
    className: "im-feature-ai",
    visual: "ai",
    image: aiAssistantImage,
  },
  {
    id: "devices",
    number: "02",
    className: "im-feature-devices",
    visual: "devices",
    image: deviceManagementImage,
  },
  {
    id: "maintenance",
    number: "03",
    className: "im-feature-maintenance",
    visual: "maintenance",
    image: maintenanceImage,
  },
  {
    id: "inventory",
    number: "04",
    className: "im-feature-inventory",
    visual: "inventory",
    image: inventoryImage,
  },
  {
    id: "quality",
    number: "05",
    className: "im-feature-quality",
    visual: "quality",
    image: qualityRiskImage,
  },
  {
    id: "analytics",
    number: "06",
    className: "im-feature-analytics",
    visual: "analytics",
    image: analyticsImage,
  },
];

function FeatureVisual({
  type,
  image,
  imageAlt,
}: {
  type: string;
  image: string;
  imageAlt: string;
}) {
  return (
    <div className={`im-feature-visual im-visual-${type}`}>
      <img
        src={image}
        alt={imageAlt}
        className="im-feature-image"
        width={1536} // the size of the files: keeps their place while they load, so links to later sections stop correctly
        height={1024}
        loading="lazy"
        decoding="async"
      />
    </div>
  );
}

export default function FeaturesSection({ language }: { language: Language }) {
  const ar = language === "ar";
  const t = landingText[language].features;

  return (
    <section className="im-capabilities" id="features" dir={ar ? "rtl" : "ltr"}>
      <div className="im-capabilities-container">
        <Reveal className="im-capabilities-heading">
          <span className="im-section-label">{t.eyebrow}</span>

          <h2>
            {t.title}<span>{t.titleAccent}</span>
          </h2>

          <p>{t.intro}</p>
        </Reveal>

        <div className="im-capabilities-grid">
          {features.map((feature, index) => {
            const content = t.items[feature.id];

            return (
              <Reveal
                key={feature.id}
                className={`im-capability-card ${feature.className}`}
                delay={index * 70}
              >
                <div className="im-capability-copy">
                  <div className="im-capability-meta">
                    <span className="im-capability-number">{feature.number}</span>
                    <span className="im-capability-category">{content.category}</span>
                  </div>

                  <h3>{content.title}</h3>
                  <p>{content.description}</p>

                  <ul className="im-capability-details">
                    {content.details.map((detail) => (
                      <li key={detail}>
                        <span aria-hidden="true">✓</span>
                        {detail}
                      </li>
                    ))}
                  </ul>
                </div>

                <FeatureVisual
                  type={feature.visual}
                  image={feature.image}
                  imageAlt={content.imageAlt}
                />
              </Reveal>
            );
          })}
        </div>
      </div>
    </section>
  );
}

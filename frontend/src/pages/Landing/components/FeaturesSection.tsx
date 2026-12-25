import Reveal from "./Reveal";
import type { Language } from "../../../locales/translations";

import aiAssistantImage from "../assets/ai.webp";
import deviceManagementImage from "../assets/device-management.webp";
import maintenanceImage from "../assets/maintenance.webp";
import inventoryImage from "../assets/inventory.webp";
import qualityRiskImage from "../assets/quality-risk-shield.webp";
import analyticsImage from "../assets/analytics-reports.webp";

const features = [
  {
    id: "ai",
    number: "01",
    ar: {
      category: "مساعدك الذكي",
      title: "توصل للجهاز اللي بتدور عليه بسهولة.",
      description: "بدل ما تتنقل بين صفحات النظام وسجلات الأجهزة، تقدر تطلب المعلومة اللي محتاجها باللغة الطبيعية. المساعد الذكي مصمم لمساعدة مهندس الأجهزة الطبية في الوصول إلى بيانات الجهاز ومعلوماته داخل نظام المستشفى، وفقًا للصلاحيات المتاحة.",
      details: ["البحث عن جهاز محدد", "الوصول إلى بياناته", "معرفة موقعه وحالته"],
      imageAlt: "المساعد الذكي للأجهزة الطبية",
    },
    en: {
      category: "AI Assistant",
      title: "Find the device you're looking for with ease.",
      description: "Instead of navigating multiple system pages and device records, you can request the information you need using natural language. The AI assistant is designed to help biomedical engineers access device data and information within the hospital system, according to their assigned permissions.",
      details: ["Search for a specific device", "Access device information", "Check its location and status"],
      imageAlt: "AI assistant for medical equipment",
    },
    className: "im-feature-ai",
    visual: "ai",
    image: aiAssistantImage,
  },
  {
    id: "devices",
    number: "02",
    ar: {
      category: "إدارة الأجهزة",
      title: "كل جهاز له سجل واضح وتاريخ يمكن الرجوع إليه.",
      description: "سجّل بيانات الأجهزة الطبية وموديلاتها والشركات المصنعة ومواقعها داخل المستشفى. احتفظ بمعلومات كل جهاز وسجلاته المرتبطة في مكان منظم يسهل الرجوع إليه.",
      details: ["بيانات الجهاز", "الموقع والقسم", "السجل الفني"],
      imageAlt: "إدارة الأجهزة الطبية",
    },
    en: {
      category: "Device Management",
      title: "Every device has a clear, accessible history.",
      description: "Record medical device details, models, manufacturers, and locations within the hospital. Keep each device's information and related records organized in one accessible place.",
      details: ["Device information", "Location and department", "Technical history"],
      imageAlt: "Medical device management",
    },
    className: "im-feature-devices",
    visual: "devices",
    image: deviceManagementImage,
  },
  {
    id: "maintenance",
    number: "03",
    ar: {
      category: "الصيانة",
      title: "تابع الصيانة من تسجيل الطلب حتى توثيق العمل.",
      description: "نظّم بلاغات الأعطال ومواعيد الصيانة الدورية، ووزّع المهام على الفنيين، وسجّل أعمال الصيانة وقطع الغيار المستخدمة لمتابعة حالة كل طلب.",
      details: ["الصيانة الدورية", "بلاغات الأعطال", "توزيع المهام"],
      imageAlt: "متابعة أعمال الصيانة والمهام",
    },
    en: {
      category: "Maintenance",
      title: "Track maintenance from request to completion.",
      description: "Organize breakdown reports and preventive maintenance schedules, assign tasks to technicians, and record maintenance work and used spare parts to track every request.",
      details: ["Preventive maintenance", "Breakdown reports", "Task assignments"],
      imageAlt: "Maintenance work and task tracking",
    },
    className: "im-feature-maintenance",
    visual: "maintenance",
    image: maintenanceImage,
  },
  {
    id: "inventory",
    number: "04",
    ar: {
      category: "قطع الغيار والمخزون",
      title: "إدارة أوضح لقطع الغيار والمخزون.",
      description: "نظّم بيانات قطع الغيار وكمياتها، وتابع حركتها واستخدامها في أعمال الصيانة، لتكون معلومات المخزون متاحة للفريق عند الحاجة.",
      details: ["بيانات القطع", "الكميات المتاحة", "تسجيل الاستخدام"],
      imageAlt: "إدارة قطع الغيار والمخزون",
    },
    en: {
      category: "Spare Parts & Inventory",
      title: "Clearer spare parts and inventory management.",
      description: "Organize spare part information and quantities, track stock movements and usage in maintenance work, and make inventory information available to the team when needed.",
      details: ["Part information", "Available quantities", "Usage records"],
      imageAlt: "Spare parts and inventory management",
    },
    className: "im-feature-inventory",
    visual: "inventory",
    image: inventoryImage,
  },
  {
    id: "quality",
    number: "05",
    ar: {
      category: "الجودة وتقييم المخاطر",
      title: "وثّق الفحوصات وتابع تقييمات المخاطر.",
      description: "احتفظ بسجلات فحوصات الجودة وتقييمات المخاطر المرتبطة بالأجهزة الطبية، مع إمكانية الرجوع إلى المعلومات ومراجعتها عند الحاجة.",
      details: ["سجلات الجودة", "تقييم المخاطر", "المستندات المرتبطة"],
      imageAlt: "الجودة وتقييم المخاطر",
    },
    en: {
      category: "Quality & Risk Assessment",
      title: "Document inspections and track risk assessments.",
      description: "Maintain quality inspection records and risk assessments associated with medical devices, with the ability to access and review information whenever needed.",
      details: ["Quality records", "Risk assessments", "Related documents"],
      imageAlt: "Quality and risk assessment",
    },
    className: "im-feature-quality",
    visual: "quality",
    image: qualityRiskImage,
  },
  {
    id: "analytics",
    number: "06",
    ar: {
      category: "التحليلات والتقارير",
      title: "افهم حالة العمل من خلال البيانات والتقارير.",
      description: "استخدم لوحة المعلومات لمتابعة مؤشرات العمل والتقارير، واستفد من البحث والتنبيهات للوصول إلى السجلات ومتابعة المستجدات داخل النظام.",
      details: ["لوحة المعلومات", "التقارير والمؤشرات", "البحث والتنبيهات"],
      imageAlt: "التحليلات والتقارير",
    },
    en: {
      category: "Analytics & Reports",
      title: "Understand operations through data and reports.",
      description: "Use the dashboard to monitor operational indicators and reports. Make use of search and notifications to access records and follow updates within the system.",
      details: ["Dashboard", "Reports and indicators", "Search and notifications"],
      imageAlt: "Analytics and reports",
    },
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

  return (
    <section className="im-capabilities" id="features" dir={ar ? "rtl" : "ltr"}>
      <div className="im-capabilities-container">
        <Reveal className="im-capabilities-heading">
          <span className="im-section-label">
            {ar ? "إمكانيات النظام" : "System Capabilities"}
          </span>

          <h2>
            {ar ? (
              <>أدوات تساعدك تدير<span> الأجهزة الطبية بكفاءة أكبر.</span></>
            ) : (
              <>Tools that help you manage<span> medical devices more efficiently.</span></>
            )}
          </h2>

          <p>
            {ar
              ? "من الوصول إلى بيانات الجهاز إلى متابعة الصيانة والمخزون والجودة والتقارير، يجمع IMedora أدوات إدارة الأجهزة الطبية في نظام واحد يخدم فريق الهندسة الطبية."
              : "From accessing device data to tracking maintenance, inventory, quality, and reports, IMedora brings medical equipment management tools together in one system for biomedical engineering teams."}
          </p>
        </Reveal>

        <div className="im-capabilities-grid">
          {features.map((feature, index) => {
            const content = ar ? feature.ar : feature.en;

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

export type ContactField = "name" | "email" | "subject" | "message";
export type ContactMessage = Record<ContactField, string>;
export type ContactErrors = Partial<Record<ContactField, "required" | "email">>;

export const contactFields: ContactField[] = ["name", "email", "subject", "message"];
export const emptyMessage: ContactMessage = { name: "", email: "", subject: "", message: "" };
export const maxLength: Record<ContactField, number> = { name: 100, email: 254, subject: 150, message: 2000 };

const EMAIL = /^[^\s@]+@[^\s@.]+(\.[^\s@.]+)+$/;

export function validateContact(message: ContactMessage): ContactErrors {
  const errors: ContactErrors = {};
  for (const field of contactFields) {
    if (!message[field].trim()) errors[field] = "required";
  }
  if (!errors.email && !EMAIL.test(message.email.trim())) errors.email = "email";
  return errors;
}

/**
 * DEMO ONLY: the backend has no contact endpoint, so this sends and stores nothing, and the page says so.
 * A real one belongs here (a request to the backend, which holds the mail settings and limits spam). Report
 * `delivered: true` only when the server has confirmed it; throw when it has not.
 */
export async function submitContact(message: ContactMessage): Promise<{ delivered: boolean }> {
  if (Object.keys(validateContact(message)).length) throw new Error("The message is not complete.");
  await new Promise((resolve) => setTimeout(resolve, 700));
  return { delivered: false };
}

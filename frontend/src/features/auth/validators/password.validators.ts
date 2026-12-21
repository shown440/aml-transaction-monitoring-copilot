/**
 * Password policy, mirrored from the backend.
 *
 * ## These rules are a copy, and are allowed to be
 *
 * The authority is `validate_password_strength` in the backend's security
 * module. Duplicating it here turns a round trip into feedback while the
 * user is still typing. The duplication is safe in one direction only: if
 * this check were ever *stricter* than the server's the user would merely
 * see an error sooner, and if it were *looser* the server would still
 * refuse — so a weak password cannot slip through either way. Nothing
 * here is a control; it is a courtesy with a fallback.
 *
 * The server's rejection is still handled. `weak_password` comes back with
 * a message naming what is missing, and the form puts it on the field.
 */

import { z } from "zod";

/** Mirrors `_MIN_PASSWORD_LENGTH` in the backend's security module. */
export const PASSWORD_MIN_LENGTH = 12;
/** Mirrors `Field(max_length=256)` on every password field. */
export const PASSWORD_MAX_LENGTH = 256;

export const passwordSchema = z
  .string()
  .min(PASSWORD_MIN_LENGTH, `At least ${String(PASSWORD_MIN_LENGTH)} characters.`)
  .max(PASSWORD_MAX_LENGTH, "Too long.")
  .refine((value) => /\p{Ll}/u.test(value), "Needs a lower-case letter.")
  .refine((value) => /\p{Lu}/u.test(value), "Needs an upper-case letter.")
  .refine((value) => /\p{Nd}/u.test(value), "Needs a digit.")
  // The backend's test is `password.isalnum()`, i.e. it demands at least
  // one character that is neither a letter nor a digit. Stated positively.
  .refine((value) => /[^\p{L}\p{N}]/u.test(value), "Needs a symbol.");

/** Rule for the "repeat the new password" field. */
export function confirmPasswordRule(getNewPassword: () => unknown) {
  return {
    validator: (_rule: unknown, value: unknown): Promise<void> => {
      if (value === undefined || value === "") return Promise.resolve();
      return value === getNewPassword()
        ? Promise.resolve()
        : Promise.reject(new Error("The two passwords do not match."));
    },
  };
}

/** Rule rejecting a new password identical to the one being replaced. */
export function differentFromCurrentRule(getCurrentPassword: () => unknown) {
  return {
    validator: (_rule: unknown, value: unknown): Promise<void> => {
      if (value === undefined || value === "") return Promise.resolve();
      return value === getCurrentPassword()
        ? Promise.reject(new Error("Choose a password you have not used here before."))
        : Promise.resolve();
    },
  };
}

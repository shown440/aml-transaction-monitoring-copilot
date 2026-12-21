/**
 * Field rules for the user directory.
 *
 * Only the identity fields live here. There is no password rule, because
 * this feature never sends a password: the server generates one on create
 * and on reset, and the policy that governs it belongs to the auth
 * feature (`@/features/auth/validators/password.validators`).
 *
 * The limits mirror `UserCreateIn` and `UserUpdateIn` in the backend's
 * auth schemas, so a rejection the server would issue is shown before the
 * request is made.
 */

import { z } from "zod";

export const emailSchema = z
  .string()
  .trim()
  .min(3, "Enter an email address.")
  .max(255, "Too long.")
  .email("That does not look like an email address.");

export const fullNameSchema = z
  .string()
  .trim()
  .min(1, "Enter a full name.")
  .max(200, "Too long.");

/**
 * Form helpers shared by the modal-driven screens.
 *
 * `Form.validateFields()` *rejects* when a field is invalid, which is an
 * awkward shape for a submit handler fired from a modal's OK button: the
 * handler cannot be awaited there, so an invalid field surfaces as an
 * unhandled promise rejection even though antd has already marked the
 * field and there is nothing left to tell the user. Several screens
 * repeated the same try/catch to swallow it; this is that one catch.
 */

import type { FormInstance } from "antd";

/**
 * The form's values, or `null` when a field failed validation.
 *
 * Returning `null` rather than re-throwing is deliberate: the per-field
 * messages antd renders are the complete report, and a toast repeating
 * them would say the same thing twice while hiding which field is wrong.
 */
export async function validatedValues<T>(form: FormInstance<T>): Promise<T | null> {
  try {
    return await form.validateFields();
  } catch {
    return null;
  }
}

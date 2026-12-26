import type { FieldValues, Path, UseFormSetError } from "react-hook-form";
import { toast } from "sonner";
import { ApiError } from "./api";

/** Map server-side field errors onto the form; fall back to a toast for general errors. Returns the message. */
export function applyServerErrors<T extends FieldValues>(err: unknown, setError?: UseFormSetError<T>, map: Record<string, string> = {}) {
  if (err instanceof ApiError) {
    let placed = false;
    if (setError) {
      for (const [k, msg] of Object.entries(err.fields)) {
        setError((map[k] ?? k) as Path<T>, { message: msg });
        placed = true;
      }
    }
    if (!placed) toast.error(err.message);
    return err.message;
  }
  toast.error("Something went wrong. Please try again.");
  return "Something went wrong.";
}

export const passwordRule = (z: typeof import("zod").z) =>
  z.string().min(10, "Use at least 10 characters").max(128).regex(/[A-Za-z]/, "Include a letter").regex(/\d/, "Include a number");

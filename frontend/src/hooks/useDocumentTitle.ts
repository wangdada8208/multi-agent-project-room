import { useEffect } from "react";
import { FALLBACK_DOCUMENT_TITLE, sanitizeDocumentTitle } from "../domain/onboardingOverlaysAndHooksGuards";

export function useDocumentTitle(title: string) {
  useEffect(() => {
    const previous = document.title;
    document.title = sanitizeDocumentTitle(title, FALLBACK_DOCUMENT_TITLE);
    return () => {
      document.title = previous;
    };
  }, [title]);
}

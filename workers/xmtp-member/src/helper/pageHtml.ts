import { HELPER_PAGE_BODY } from "./page/body.ts";
import { HELPER_PAGE_HEAD } from "./page/head.ts";
import { HELPER_PAGE_SCRIPT_ACTIONS } from "./page/scriptActions.ts";
import { HELPER_PAGE_SCRIPT_CORE } from "./page/scriptCore.ts";
import { HELPER_PAGE_SCRIPT_RENDERING } from "./page/scriptRendering.ts";

export const HELPER_PAGE_HTML = HELPER_PAGE_HEAD
  + HELPER_PAGE_BODY
  + HELPER_PAGE_SCRIPT_CORE
  + HELPER_PAGE_SCRIPT_RENDERING
  + HELPER_PAGE_SCRIPT_ACTIONS;

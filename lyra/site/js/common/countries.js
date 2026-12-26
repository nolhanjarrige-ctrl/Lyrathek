/* La carte du monde et le nom des pays */
import { LOCALE } from "./i18n.js";

let world = null;
/* { viewBox, paths: { FR: tracé }, dots: { petits pays }, other }, gardée après la première lecture */
export async function loadWorld() {
  return world ??= await (await fetch(new URL("../../data/world.json", import.meta.url))).json();
}
const NAMES = (() => { try { return new Intl.DisplayNames([LOCALE], { type: "region" }); } catch (e) { return null; } })();
export const countryName = c => { try { return NAMES.of(c); } catch (e) { return c; } };

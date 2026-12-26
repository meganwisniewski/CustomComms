/** Split message text into plain-text and link parts. Only http(s) URLs become
 *  links; everything is rendered as text by React, so nothing in a message can
 *  inject markup. Trailing punctuation stays outside the link. */
export type Part = { text: string; href?: string };

const URL_RE = /\bhttps?:\/\/[^\s<>"]+/gi;

export function linkParts(text: string): Part[] {
  const out: Part[] = [];
  let last = 0;
  for (const m of text.matchAll(URL_RE)) {
    let url = m[0];
    const trail = url.match(/[).,!?;:'"\]]+$/);
    if (trail) url = url.slice(0, -trail[0].length);
    const start = m.index ?? 0;
    if (start > last) out.push({ text: text.slice(last, start) });
    out.push({ text: url, href: url });
    last = start + url.length;
  }
  if (last < text.length) out.push({ text: text.slice(last) });
  return out.length ? out : [{ text }];
}

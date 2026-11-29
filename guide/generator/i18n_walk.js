var I18N_INLINE = ["A","B","CODE","EM","I","KBD","SMALL","STRONG","SUP","SUB","BR","MARK","U","S","SPAN","KBD"];
var I18N_HANGUL = /[가-힣]/;
var I18N_SKIP = "pre, details.original .orig, script, style, svg.ico, .notranslate";
var I18N_ATTRS = ["title", "aria-label", "placeholder", "alt", "data-title", "data-toc"];
function i18nInlineOnly(el) {
  for (var i = 0; i < el.children.length; i++) {
    var c = el.children[i];
    if (I18N_INLINE.indexOf(c.tagName.toUpperCase()) < 0) return false;
    if (!i18nInlineOnly(c)) return false;
  }
  return true;
}
function i18nWalk(el, onUnit, onText, onAttr) {
  if (el.nodeType !== 1 || (el.closest && el.closest(I18N_SKIP))) return;
  for (var a = 0; a < I18N_ATTRS.length; a++) {
    var v = el.getAttribute(I18N_ATTRS[a]);
    if (v && I18N_HANGUL.test(v)) onAttr(el, I18N_ATTRS[a], v);
  }
  if (!I18N_HANGUL.test(el.textContent)) {
    for (var k = 0; k < el.children.length; k++) i18nWalk(el.children[k], onUnit, onText, onAttr);
    return;
  }
  var tag = el.tagName.toLowerCase();
  if (tag === "text" || tag === "tspan") { onText(el.firstChild && el.childNodes.length === 1 ? el.firstChild : null, el); return; }
  if (tag !== "svg" && tag !== "g" && el.children.length < 40 && i18nInlineOnly(el)) { onUnit(el); return; }
  for (var n = el.firstChild; n; n = n.nextSibling) {
    if (n.nodeType === 3 && I18N_HANGUL.test(n.nodeValue)) onText(n, el);
    else if (n.nodeType === 1) i18nWalk(n, onUnit, onText, onAttr);
  }
}

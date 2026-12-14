// Imperion: reproduce how the original Pillow renderer placed text.
//
// .ink centres one line of text on its ink, from the font's ascent down to
// the lowest descender actually present, instead of on the line box. So
// "Helots" and "Persian roads" sit at slightly different heights, as on the
// original cards. A new game should not need this.
window.cardkitHooks = (window.cardkitHooks || []).concat([
  (card) => {
    const canvas = document.createElement("canvas").getContext("2d");
    for (const el of card.querySelectorAll(".ink")) {
      const style = getComputedStyle(el);
      canvas.font = `${style.fontStyle} ${style.fontWeight} ${style.fontSize} ${style.fontFamily}`;
      const m = canvas.measureText(el.textContent.trim());
      const shift = (m.fontBoundingBoxDescent - Math.max(0, m.actualBoundingBoxDescent)) / 2;
      el.style.translate = `0 ${shift}px`;
    }
  },
]);

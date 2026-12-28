// The word without the punctuation around it: "(kitin)?" -> "(", "kitin", ")?"
const parts = (word) => word.match(/^([^\p{L}\p{N}]*)(.*?)([^\p{L}\p{N}]*)$/su).slice(1);
const plain = (word) => parts(word)[1].toLowerCase();

/** The corrected question in pieces, [text, changed]: changed for the words that differ from the typed ones. */
export function markCorrections(typed, corrected) {
  const pieces = corrected.split(/(\s+)/); // words, with the spaces between them at the odd places
  const before = typed.split(/\s+/).map(plain);
  const after = pieces.filter((_, i) => i % 2 === 0).map(plain);
  // same[i][j]: how many words the rest of both texts have in common, in this order
  const same = Array.from({ length: before.length + 1 }, () => new Array(after.length + 1).fill(0));
  for (let i = before.length - 1; i >= 0; i--)
    for (let j = after.length - 1; j >= 0; j--)
      same[i][j] = before[i] === after[j] ? same[i + 1][j + 1] + 1 : Math.max(same[i + 1][j], same[i][j + 1]);
  const kept = new Set();
  for (let i = 0, j = 0; i < before.length && j < after.length; ) {
    if (before[i] === after[j]) {
      kept.add(j++);
      i++;
    } else if (same[i + 1][j] >= same[i][j + 1]) i++;
    else j++;
  }
  return pieces.flatMap((piece, i) => {
    if (i % 2 || kept.has(i / 2)) return [[piece, false]];
    const [start, word, end] = parts(piece);
    return [[start, false], [word, true], [end, false]].filter(([text]) => text);
  });
}

/** Which of `n` points get a label below the chart: five spread over the width, fewer where `label(i)` would run into its neighbour. */
export function tickIndexes(n, width, label) {
  for (const parts of [4, 3, 2, 1]) {
    const at = [...new Set(Array.from({ length: parts + 1 }, (_, i) => Math.round((i / parts) * (n - 1))))];
    const wide = Math.max(...at.map((i) => String(label(i)).length)) * 5 + 8;   // font size 10
    // the outer labels begin and end at the edge: between them and the next one, which is centred, one and a half have to fit
    if (parts === 1 || width / parts >= wide * 1.5) return at;
  }
  return [0];
}

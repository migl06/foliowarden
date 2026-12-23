import QRCode from 'qrcode';

// Frameless QR code: light dots and rounded finder eyes, drawn straight onto the dark card.
// The phone app reads inverted codes (jsQR, inversionAttempts 'attemptBoth').
export function qrSvg(text) {
  const { size, data } = QRCode.create(text, { errorCorrectionLevel: 'M' }).modules;
  const inEye = (x, y) => (x < 7 || x >= size - 7) && y < 7 || x < 7 && y >= size - 7;
  let dots = '';
  for (let y = 0; y < size; y++) {
    for (let x = 0; x < size; x++) {
      if (data[y * size + x] && !inEye(x, y)) dots += `<circle cx="${x + 0.5}" cy="${y + 0.5}" r="0.44"/>`;
    }
  }
  const eyes = [[0, 0], [size - 7, 0], [0, size - 7]].map(([x, y]) =>
    `<rect x="${x + 0.5}" y="${y + 0.5}" width="6" height="6" rx="1.9" fill="none" stroke="#38bdf8"/>`
    + `<rect x="${x + 2}" y="${y + 2}" width="3" height="3" rx="1" fill="#38bdf8"/>`).join('');
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${size} ${size}"><g fill="#e2e8f0">${dots}</g>${eyes}</svg>`;
}

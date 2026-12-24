import QRCode from 'qrcode';

// Plain black on white with the standard quiet zone: the phone's scanner (jsQR) often misses styled codes.
const QUIET = 4;

export function qrSvg(text) {
  const { size, data } = QRCode.create(text, { errorCorrectionLevel: 'M' }).modules;
  let path = '';
  for (let y = 0; y < size; y++) {
    for (let x = 0; x < size; x++) {
      if (data[y * size + x]) path += `M${x + QUIET} ${y + QUIET}h1v1h-1z`;
    }
  }
  const full = size + 2 * QUIET;
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${full} ${full}" shape-rendering="crispEdges">`
    + `<rect width="${full}" height="${full}" rx="2" fill="#fff"/><path fill="#000" d="${path}"/></svg>`;
}

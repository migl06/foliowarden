/** SHA-256 of a text (as UTF-8) or of bytes, in hex. */
export async function sha256(body) {
  const sum = await crypto.subtle.digest('SHA-256', typeof body === 'string' ? new TextEncoder().encode(body) : body);
  return [...new Uint8Array(sum)].map((b) => b.toString(16).padStart(2, '0')).join('');
}

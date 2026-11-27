import { sha256 } from './fingerprint';

describe('sha256', () => {
  it('gives the standard SHA-256 of "abc", as Python would', async () => {
    // the published test value for "abc" (FIPS 180-2), = hashlib.sha256(b"abc").hexdigest()
    expect(await sha256(new Blob(['abc']))).toBe(
      'ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad',
    );
  });
});

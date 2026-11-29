import { environment as local } from './environment';
import { environment as prod } from './environment.prod';

describe('environments', () => {
  it('have the same settings, so the swap at build time never drops one', () => {
    expect(Object.keys(prod).sort()).toEqual(Object.keys(local).sort());
  });

  it('point production at AWS: HTTPS API, results on the same address as the site', () => {
    expect(prod.apiBase).toMatch(/^https:\/\//);
    expect(prod.resultsBase).toBe('/results');
  });
});

/**
 * Where the app finds the backend. This file is for local work (ng serve): the FastAPI
 * server (api.py). `ng build` swaps in environment.prod.ts instead (fileReplacements in
 * angular.json), so the same code talks to AWS.
 */
export const environment = {
  apiBase: 'http://localhost:8000', // /upload-url and /jobs/{id}
  resultsBase: 'http://localhost:8000/results', // <job id>/deck.json, export.md, pages/*.png
};

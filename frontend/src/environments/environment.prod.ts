/** The AWS addresses, swapped in by `ng build` (see environment.ts). */
export const environment = {
  apiBase: 'https://g0qidth8hk.execute-api.us-east-1.amazonaws.com', // API Gateway
  // the same CloudFront address as the site: no CORS, and /results/<id>/... is
  // exactly the S3 path results/<id>/... in the data bucket
  resultsBase: '/results',
};

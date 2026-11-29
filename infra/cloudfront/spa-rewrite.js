// CloudFront Function (runs before every request for the site).
// Angular routes like /deck/<id>/slide-3 are not files in the bucket: send them to
// index.html, and Angular shows the right screen. Real files (main-X.js, favicon.ico)
// have a dot in their last part and pass through unchanged.
function handler(event) {
  var request = event.request;
  var last = request.uri.split('/').pop();
  if (last.indexOf('.') === -1) {
    request.uri = '/index.html';
  }
  return request;
}

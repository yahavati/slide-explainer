import { HttpErrorResponse } from '@angular/common/http';

/**
 * The HTTP status of a failed request, so a page can say what went wrong:
 * 404 no such deck, 409 not finished, 0 no answer at all (the server is not running).
 * -1 when the error is not an HTTP error (should not happen; shown as a general message).
 */
export function errorStatus(error: unknown): number {
  return error instanceof HttpErrorResponse ? error.status : -1;
}

/** One validation problem, tied to a location in the payload. */
export interface Issue {
  path: string;
  message: string;
}

/**
 * A rejection that maps to an HTTP status.
 * `publicMessage` is safe to return to the caller; `detail` is for server logs only
 * (never echo signatures, secrets or file contents back to the client).
 */
export class IngestError extends Error {
  status: number;
  publicMessage: string;
  issues: Issue[];

  constructor(status: number, publicMessage: string, detail: string = publicMessage, issues: Issue[] = []) {
    super(detail);
    this.name = "IngestError";
    this.status = status;
    this.publicMessage = publicMessage;
    this.issues = issues;
  }
}

export const reject = {
  badRequest: (detail: string, issues: Issue[] = []) => new IngestError(400, "bad request", detail, issues),
  unauthorized: (detail: string) => new IngestError(401, "unauthorized", detail),
  conflict: (detail: string) => new IngestError(409, "conflict", detail),
  unsupported: (detail: string, issues: Issue[] = []) => new IngestError(415, "unsupported file type", detail, issues),
  unprocessable: (detail: string, issues: Issue[] = []) => new IngestError(422, "unprocessable", detail, issues),
};

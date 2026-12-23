/**
 * The forms and the size of a manuscript that the two tools for manuscripts take, and the sentence of the article on them.
 *
 * The server decides both (backend/api/v1/_upload_utils.py: MANUSCRIPT_EXT; the setting MAX_FILE_UPLOAD_MB), and
 * docs/WHAT_THE_APPLICATION_IMPORTS.md says the same. A test of the backend holds this file to the two.
 */
export const MANUSCRIPT_FORMS = ['.pdf', '.tex', '.latex', '.docx', '.txt', '.xml', '.nxml'];
export const MANUSCRIPT_FORMS_IN_WORDS = 'PDF, Word (.docx), LaTeX, plain text (.txt) and JATS XML';
export const MAX_MANUSCRIPT_MB = 25;
export const MAX_MANUSCRIPT_BYTES = MAX_MANUSCRIPT_MB * 1024 * 1024;

// The sentence of the article (Implementation, "The platform around Guardian").
export const NOT_EVALUATED = 'Neither of the two tools for manuscripts has been evaluated on independent manuscripts, '
  + 'and their output is not to be read as a verification of a manuscript.';

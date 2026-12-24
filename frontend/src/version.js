/**
 * The version of the software, as the footer shows it.
 *
 * It is given to the build (REACT_APP_VERSION); where none is given, the fallback is the version too. A test of the
 * backend holds the fallback to the one version of the software (backend/stickforstats/version.py).
 */
export const VERSION = process.env.REACT_APP_VERSION || '1.3.0';

/**
 * What a chart drew: for the tests of the charts.
 *
 * A chart of d3 draws shapes into an SVG. A shape has no role and no label that a test could ask
 * for as a reader would, so the tests of a chart read the shapes themselves. They do it through
 * these functions, which are no part of the application.
 */

/** The shapes of a drawing that match a CSS selector, in the order in which they were drawn. */
export const drawn = (svg, selector) => Array.from(svg.querySelectorAll(selector));

/** The texts of the shapes that match. */
export const textsOf = (svg, selector) => drawn(svg, selector).map((shape) => shape.textContent);

/** One attribute of each shape that matches, as it was written. */
export const attributesOf = (svg, selector, name) => drawn(svg, selector).map((shape) => shape.getAttribute(name));

/** The number of points that a drawn line passes through: one "M", then one "L" for each further point. */
export const pointsOfALine = (d) => (String(d).match(/[ML]/g) || []).length;

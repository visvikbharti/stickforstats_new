# Preparing data for the Verifier: a guide for researchers

This guide is for a researcher who uses the site, not for a developer. Part 1 is on the Verifier
(the page `/manuscript-verifier`): what to upload, how a reported result is matched to the columns
of a table, which designs can be computed again, and what the report shows of the match. Part 2
says, for the analysis hub and for the genomics page, what the list of the files that the
application imports ([WHAT_THE_APPLICATION_IMPORTS.md](WHAT_THE_APPLICATION_IMPORTS.md)) does not
say already. What is not implemented is said here as not implemented.

The Verifier has not been evaluated on independent manuscripts, and its output is not to be read
as a verification of a manuscript. Its best outcome for a claim has the name "Statistic reproduced", and that
name means this and no more: the reported test statistic was computed again from the uploaded data
and agrees with the report, within its rounding or 2%; this does not say that the analysis was the
right one, and the p-value and the effect size are not compared.

## Part 1: The Verifier

### 1. What you upload

You upload the files of one submission together: the text, and the table or tables that its
results were computed from. Each file is taken by its extension.

| The file | Extensions | It is read as |
|---|---|---|
| The text of the manuscript, or of a supplement | `.docx`, `.pdf`, `.tex`, `.latex`, `.txt`, `.xml`, `.nxml` | text, in which results are looked for |
| A table of data | `.csv`, `.tsv`, `.tab`, `.dat`, `.xlsx`, `.xls`, `.sav`, `.sas7bdat`, `.dta`, `.json` | a table, against which a result can be computed again |
| A picture of a figure or of a page | `.png`, `.jpg`, `.jpeg`, `.tif`, `.tiff`, `.bmp`, `.gif`, `.webp` | text, by optical character recognition, where the server has it installed |

- A `.txt` file is read as text of the manuscript, never as a table. Save a table as `.csv`.
- Of a workbook (`.xlsx`, `.xls`) only the first sheet is read. A choice of the sheet is not
  implemented: put the table on the first sheet, or save the sheet as `.csv`.
- At most 50 files in one upload, each of at most 25 MB. Of a table at most 1,000,000 rows are
  read, and a table of more than 10,000 columns is refused.
- A text is read most reliably as `.docx` or `.txt`, and a table as `.csv`.
- Only the files that you upload are read. The Verifier downloads nothing.

### 2. What is read as a result

A result is read from the text when it stands there with its test statistic, as in
`t(38) = 2.41, p = 0.021`. A p-value without a test statistic is not read as a result. Each result
that was read is one "claim" of the report, numbered C001, C002 and so on in the order of the text.
The way a statistic is written matters: a chi-square statistic written with the Greek letter, as
in `χ²(1) = 4.21`, is read, and one written as `chi2(1) = 4.21` or `X2(1) = 4.21` is not.

### 3. How to prepare the table

1. **One row for each observation.** One measurement of one subject is one row. A table of means,
   of standard deviations or of counts cannot be used.
2. **One column of values for each measured variable**, and it holds numbers only. A column that
   holds TRUE and FALSE is a column of categories and is never tested as numbers.
3. **Groups are given by a column that names the group of each row**, and not by one column of
   values for each group. For two groups this column has exactly two different entries (for
   example `control` and `treated`); for several groups it has from 3 to 12 different entries and
   is not a column of numbers.
4. **Pairs are given in the same layout**: one column of values, and a column with two different
   entries (for example `before` and `after`). The pairs are made by the order of the rows: the
   first row of one entry belongs to the first row of the other, the second to the second, and so
   on. Both entries need the same number of rows. A column that names the subject is not read for
   the pairs: sort the rows so that the subjects stand in the same order under both entries.
5. **Name the columns as the sentence of the result names the variables.** This is what the match
   rests on (section 4). A column `reaction_time` is found in a sentence that says "reaction time".
6. **Leave out what the result was not computed from.** A second column of values, or a second
   column with two entries, makes a match fail unless the sentence names the column that was used.

### 4. How a result is matched to columns: the rules

The rules are those of the code (`backend/core/manuscript/claim_data_linker.py` and
`test_resolver.py`). There is no other source of a match: no dictionary of synonyms, no units, no
codes such as `1 = control`.

1. **The sentence.** A result is compared with the sentence in which it stands, and with no other
   part of the text. The sentence ends at a full stop, a question mark or an exclamation mark that
   is followed by a space.
2. **A column is named by the sentence** when its name occurs in it, letter for letter, after both
   were put in small letters and every run of characters that are not letters or digits was made
   one space. So `Reaction_Time`, `reaction-time` and "reaction time" are the same; `rt` and
   "reaction time" are not. A short name is found inside a longer word: a column `age` is named by
   a sentence that says "percentage".
3. **Which test.** A t statistic is taken as a t-test of two groups; the words "paired",
   "repeated", "within-subject" or "matched" in the name of the test make it a paired test,
   "Welch" makes it Welch's test, and "independent", "two-sample" or "Student" Student's test.
   Where the sentence does not say which t-test it was, the tests that the printed degrees of
   freedom allow are all computed, and the report names the one that reproduces the statistic, or
   says that the test is not determined. A correlation is Pearson's unless the sentence names
   Spearman or Kendall. An F statistic is taken as a one-way ANOVA.
4. **Two groups** (t-tests, Mann-Whitney test). The values are a column of numbers; the groups are
   a column with exactly two different entries. Of each kind one column is chosen: the one that the
   sentence names when it names exactly one; or, when it names none, the only one that the table
   has. In every other case the result is not matched. The two groups are the two entries in the
   order in which they first stand in the table. Rows with a missing value are left out; in a
   paired test a pair with a missing value is left out as a pair, and the report says how many.
5. **Two columns** (Pearson's, Spearman's, Kendall's correlation). The two columns of numbers that
   the sentence names are taken, in the order of the table; if it names fewer than two, the two
   columns of numbers of a table that has exactly two. A row with a missing value in either column
   is left out of both, and the report says how many.
6. **Several groups** (one-way ANOVA, Kruskal-Wallis test). As for two groups, with a column of 3
   to 12 different entries for the groups.
7. **A column of TRUE and FALSE** can name groups and is never the values. In a table that has
   such a column a result is matched only when its sentence names the column of the values.
8. **Several tables.** A result is tried against the uploaded tables one after another, and the
   first table in which the rules above find a match is taken. Where the sentence points to a
   table ("Supplementary Table S3", "Additional file 2") and the pointer leads to one of the
   uploaded files, by a link in the text or by the name of the file, that file is tried first; if
   it gives no match and another table does, the report says that the cited data did not match.
9. **Agreement.** The statistic that was computed again agrees with the reported one when it lies
   within the rounding of the reported number (half a unit of its last printed digit) or within
   2% of it. For a t statistic and for the Mann-Whitney U the sign is not compared, because it
   depends on which group stands first.

### 5. The designs that can be computed again

| The reported result | Computed again as | The table needs |
|---|---|---|
| t-test of two groups (Student's, Welch's) | the same test | a column of values, a column with two entries |
| Paired t-test | the same test | the same, with as many rows under one entry as under the other, in the same order |
| Mann-Whitney test | the same test | a column of values, a column with two entries |
| One-way ANOVA | the same test | a column of values, a column with 3 to 12 entries |
| Kruskal-Wallis test | the same test | a column of values, a column with 3 to 12 entries |
| Pearson's, Spearman's, Kendall's correlation | the same coefficient | two columns of values |

Not computed again, whatever is uploaded: a chi-square test; a coefficient of a regression; an
odds ratio or a hazard ratio; a z statistic; a Shapiro-Wilk statistic. The report says of such a
result that its kind of analysis is not supported. Two more are not computed again, and the
report does not say so in those words: a one-sample t-test is read as a t-test without its kind
and is reported as a claim to which no uploaded data could be matched; and the F of an ANOVA
with more than one factor or with repeated measures is taken for the F of a one-way ANOVA, which
is another test.

### 6. What the report shows of a match, and what you cannot do

For each claim the page shows the reported result, the name of its outcome, the test that was run
again with its statistic, the reported p-value beside the one computed again, the file in which
the claim stands, and how its table was chosen (by the content of the table, or by a pointer in
the sentence). It lists each uploaded file with what it was read as, and for a table its numbers
of rows and of columns.

**Neither the page nor the answer of the route names the columns that a claim was matched to.**
The answer of the route (`POST /api/v1/verify/bundle/`) names the table, under
`linked_dataset_id`, and it names a column in a note in two cases only: when rows were left out
for a missing value, and when a column of TRUE and FALSE was not tested as numbers.

**A match cannot be inspected column by column or corrected on the page.** There is no control
with which you choose the columns of a claim, and none with which you confirm a match that was
not certain. What you can do is this:

- Check the match by the numbers. For a table prepared as in section 3 the rules of section 4
  leave one possible match; compare the statistic that the report computed with the one you get
  from that column and that grouping in your own software.
- Steer the match by the files. Rename a column so that the sentence names it, or upload a copy
  of the table that holds only the column of values and the column of groups of that result.
- Read "Statistic reproduced" as section 4, rule 9, defines it. A statistic can be reproduced from
  a column that the authors did not use, if the table has columns with similar values. The fewer
  columns the table has that the sentence could name, the less room there is for that.

### 7. Worked examples

The files are in [`docs/examples/verifier/`](examples/verifier/). Upload the `.txt` and the `.csv`
of one example together. A test of the backend puts each pair through the route of the page and
compares the answer with this table.

| Example | The sentence of the text | The table | What the report says |
|---|---|---|---|
| `two_groups` | Weight was higher in the treated group than in the control group, t(18) = 4.17, p < 0.001. | 20 rows: `animal`, `group` (control, treated), `weight` | Statistic reproduced. The sentence does not say which t-test; with 18 degrees of freedom Student's and Welch's test are both possible and both reproduce the statistic, so the test is not determined. |
| `paired` | A paired t-test showed that the score changed with time, t(11) = 3.18, p = 0.009. | 24 rows: `subject`, `time` (before, after), `score` | Statistic reproduced, by the paired t-test. The pairs are the rows of `before` and of `after` in their order. |
| `two_columns` | Reaction time was correlated with age, r = 0.59, p < 0.001. | 30 rows: `participant`, `age`, `reaction_time` | Statistic reproduced, by Pearson's correlation, which is taken where the sentence names no other. |
| `several_groups` | The response differed between the three levels of dose, F(2, 27) = 9.91, p < 0.001. | 30 rows: `plant`, `dose` (low, medium, high), `response` | Statistic reproduced, by a one-way ANOVA. |
| `not_matched` | The two groups did not differ, t(18) = 0.22, p = 0.831. | 20 rows: `group` (a, b), `height`, `mass` | Not computed again: no uploaded data could be matched. The table has two columns of values and the sentence names neither. |

In the last example the statistic is that of `height`. Write "The two groups did not differ in
height" and the result is matched and reproduced; the same test of the backend holds that too.

The script `make_the_examples.py` in the same folder wrote the files, and computed the statistic
of each sentence from its table.

### 8. When a result is not computed again

The report says which of four cases it was, and what you can do.

| What happened | What you can do |
|---|---|
| No statistical claim was found in the text. | Check that the file holds the full text of the results, and that a result stands there with its test statistic, as in t(38) = 2.41, p = 0.021: a p-value without one is not read as a claim. |
| A claim was found, and no uploaded data could be matched to it. | Upload the table that the result was computed from, with one row for each observation and with the columns named as they are in the sentence of the claim. Of a workbook only the first sheet is read. |
| The claim is of a kind of analysis that the verifier does not support. | Compute this result again in the software that the authors used: the verifier computes t-tests of two groups, the paired t-test, the Mann-Whitney test, one-way ANOVA, the Kruskal-Wallis test, and Pearson's, Spearman's and Kendall's correlations. |
| The processing failed. | Correct what the reason names, and send the files again: a text is read most reliably as .docx or .txt, and a table as .csv. |

## Part 2: The analysis hub and the genomics page

[WHAT_THE_APPLICATION_IMPORTS.md](WHAT_THE_APPLICATION_IMPORTS.md) gives the forms of the files
and their limits. This part adds the layout and what you declare.

### The analysis hub

- **Layout.** One row for each observation. For groups: a column of values and a column that
  names the group of each row. A group coded 0 is a group. A row whose cell in the group column
  is empty takes no part in that analysis, and the page says how many rows were left out.
- **Pairs.** Two columns of values: the two cells of a row are one pair. A row with a number in
  one of the two columns only is left out as a whole and is counted.
- **What you declare.** Guardian's panel has two boxes, and neither is ticked beforehand: "Every
  row is another subject", and, for the t-tests and the ANOVA, "The outcome is a continuous
  measurement". Guardian cannot see either in the values. With nothing declared a result reads
  "unverified". A declaration holds for the data, the test and the columns it was made for.
- **A column of identifiers is not read by the pages of the hub.** The check of the server takes
  the identifier of the unit of each observation in a request (`unit_ids`; see "The unit of
  analysis" in [RELEASE_NOTES_v1.3.0.md](RELEASE_NOTES_v1.3.0.md)), and no page of the hub sends
  one: on a page the unit is declared with the first box, and not read from a column.

### The genomics page

- **Two files.** A table of raw counts, with one row for each gene and one column for each
  sample, and a sample sheet, with one row for each sample.
- **The subject.** The page asks for the subject of every sample, and nothing is declared until
  you declare it: either a column of the sheet holds the subject (patient, animal or culture) of
  every sample, and you choose that column, or you declare that every sample comes from another
  subject. This column is what the design check reads: it is how two samples of one patient are
  known to belong together, which the counts do not show.
- **A worked example** from a public accession to the exported script is in Additional file 1 of
  the article, section S1.6, and its script is `paper/replication/case_study_4/worked_example.py`.

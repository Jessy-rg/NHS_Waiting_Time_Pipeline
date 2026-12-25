# A&E data quality report

## Why I did this

I want to use NHS England's A&E data to answer questions like "Are waits
worse in winter?" and "Which regions do best?". But those answers are only
worth something if the data underneath is right. So before doing any
analysis, I checked the data properly and wrote down everything I found.

## How I went about it

I worked through it in four steps:

1. Download the official files straight from NHS England.
2. Check each file on its own: does it add up, and do the numbers make sense?
3. Fix any problems, and write down each fix so it can be repeated.
4. Compare my totals with NHS England's own published figures.

All of the checks are built into my Python script, so they run the same way
every time new data comes out.

## The data

The data comes from NHS England's "A&E Attendances and Emergency Admissions"
statistics. They publish one CSV file a month, and I used 43 of them,
from April 2023 to October 2026.

Each row is one organisation in one month, usually a hospital trust, but
sometimes a walk-in centre or urgent care site. The number of organisations
changes a little from month to month: the smallest month has 190 and the
largest has 204.

## What I checked

Does each file add up?
Every file has a "Total" row for the whole of England. I added up all the
organisations and checked they came to the same number. If they didn't,
it would mean rows were missing or counted twice.

Do the numbers make sense?
The number of people who waited over 4 hours can never be more than the
number who attended. If it was, something would be wrong with the data.

Is it the right month?
The month written inside each file should match the month in its file name.
Otherwise, data could end up in the wrong month without anyone noticing.

All 43 months passed all three checks.

## Problems I found

Problem 1: Extra empty columns
- Problem - The file had 6 extra empty columns, one of them named "a".
- Months affected - September 2024.
- What I did - Removed them. They had no data in them, and without this fix
  my script would have stopped on that file.

Problem 2: Missing 4-hour data
- Problem - 14 trusts were trialling a new A&E standard and didn't report
  4-hour waits.
- Months affected - April and May 2023.
- What I did - Kept their attendance numbers, but left them out of the
  4-hour figures. Including them would make performance look better than
  it really was.

Problem 3: One trust didn't send its data
- Problem - The Walton Centre didn't submit data.
- Months affected - September 2024.
- What I did - Made a note of it. NHS England doesn't fill in missing A&E
  data, so the England total for that month is slightly low.

## Do my numbers match the official figures?

The checks above only show that each file agrees with itself. To be sure
my cleaned data is right, I compared it with NHS England's published
monthly reports for one month in each year:

- April 2023 - Matches, allowing for the report's rounding and the
  14 trusts left out of the 4-hour figures.
- September 2024 - Matches exactly.
- September 2026 - Matches exactly.

For example, in September 2026 I counted 2,444,743 attendances, which is
exactly the official figure.

## How I calculate the main numbers

I've written these down so the analysis and dashboard always use the same
definitions:

- Attendances = everyone who came to A&E, including booked appointments.
  The official totals only match when booked appointments are included.
- Seen within 4 hours = attendances minus those who waited over 4 hours.
- 4-hour performance = seen within 4 hours, divided by attendances.

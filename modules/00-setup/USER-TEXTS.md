# Texts shown to the taxpayer

Plain language. Show these as written; fill in only the bracketed parts.

## ask_notion

Before we start, where would you like to keep your tax information?

1. In Notion. I already use it.
2. In Notion. I would like to set it up.
3. Only on this computer. No Notion.

Notion is a free note-taking and table tool. Keeping your information there
gives you tables you can open on your phone and read without any technical
knowledge. Option 3 works just as well, and you can move to Notion later.

## create_account

Setting up Notion takes about five minutes.

1. Go to notion.so and choose "Sign up". The free plan is enough.
2. Sign in with the method you like best, on Notion's own page.
3. When Notion asks you to create a workspace, accept the suggested one.

I will never ask you for your Notion password or any key in this chat.

## connect_notion

Next, connect Notion to this assistant. You do this once, in the settings of
the assistant, not in the chat. [Short steps for your assistant are shown here.]
When Notion asks which pages I may use, give me access to just one page, for
example an empty page called "Zurich Tax", and not to your whole workspace. If
your assistant only offers the whole workspace, that works too, but I will only
touch the "Zurich Tax" page. Tell me when you are done.

## connection_ok

The connection works. I created a small test page, read it back and removed it.

## connection_failed

I could not reach Notion. Nothing was saved. You can try again, or keep
everything on this computer for now and move to Notion later.

## consent_screen

What goes where

Goes to Notion (only if you chose Notion):
- Your answers to the tax questions, for example "no children" or "rent".
  An answer that contains your AHV number, your IBAN or a policy number follows
  the choice you make below for that number. The same goes for such a number
  typed into any other text.
- Facts that repeat every year: names, addresses, employers, bank account
  names, insurers and pension providers.
- Which documents are received or missing, and the folder name on your
  computer where each one is kept.
- Comparisons and your choices, and the figures for each year.

Stays on this computer, always:
- Your original documents: payslips, statements, certificates, scans and PDFs.
  They are never uploaded to Notion.
- Anything you choose to keep local below.
- Your log-in details for the tax portal. I never ask for them. You log in and
  press the final submit button yourself.

Notion is a service run by another company. Whatever you store there is
subject to their terms. You can delete the "Zurich Tax" page at any time.

Do you agree? [Yes, continue / No, keep everything on this computer]

## identifier_choice

For your [AHV number / IBAN / insurance policy numbers], what should I do?

1. Store it. The full number is kept with your other facts.
2. Store it hidden. Only the last four characters go to Notion; the rest is
   hidden. The full number stays on this computer, so I can still use it when
   I fill in your return (for example the IBAN for a refund).
3. Keep it on this computer only. It is never sent to Notion.

This choice also applies to every answer and every note that contains that
number. If you are unsure, choose 3. You can change your mind later; see
"change_identifier_choice".

## vault_ready

Your tax records are ready.
[Notion: The page "Zurich Tax" now has seven tables: Master data, Tax years,
Answers, Documents, Deductions and choices, Results and Yearly confirmations.
Each has a view that is easy to read. Please change things only through the
"Changed value" column of the yearly list; if you edit another table directly,
I will notice and treat it as a change.]
[Computer: Your records are a private folder on this computer.]
Everything is saved as we go, so you can stop at any time and pick up again.
If Notion cannot be reached for a moment, your answers are kept here and sent
to Notion as soon as it works again.

## declined_notion

No problem. Everything stays on this computer. The steps and results are the
same, and you can move to Notion later without losing anything.

## move_to_notion_offer

You are keeping everything on this computer. Would you like to move it to
Notion now? Nothing is deleted from this computer. You will see the
"what goes where" screen again first, and you choose again for your AHV number,
IBAN and policy numbers. The choices you made for this computer are not reused.

## change_identifier_choice

You already stored your [AHV number / IBAN / insurance policy numbers] in Notion
and now you would rather not have it there. I can switch it:

1. Hidden. The rows already in Notion show only the last four characters.
2. Only on this computer. The rows already in Notion show "(kept on this
   computer)".

In both cases I first copy the full number to this computer, then rewrite every
earlier row and every answer that contains it, and I use your new choice from
now on. Notion may keep earlier versions of a page in its own page history for
a while. If you want those gone too, open the page history in Notion and delete
it there, or delete the "Zurich Tax" page. To show a number in Notion again, I
show you the "what goes where" screen first.

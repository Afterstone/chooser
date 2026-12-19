# Localhost-only home page and personal links instead of accounts

v1 has no accounts and no login. The home page, where Experiments and Templates are created and listed, only answers requests from localhost. Inside an Experiment, every person, Facilitators included, is identified only by their personal secret link, and Facilitator is a role on that person. This is a deliberate stopgap: v1 runs on one laptop for a live meeting of trusted colleagues, so accounts would add setup friction without adding much security. It is meant to be replaced by a real authentication model when Chooser becomes a self-hosted web app.

## Considered Options

- **Accounts with roles**: postponed. They are the target for the web app version, but too heavy for v1.
- **Whoever is on localhost is the Facilitator**: rejected. It ties the role to a machine instead of a person, and makes several Facilitators awkward.
- **Separate Facilitator and Participant links**: rejected. A Facilitator who also takes part would need two browser tabs.

## Consequences

- Anyone holding a link has that person's powers, so links must be long, random and never shown in shared views.
- The localhost check is the only protection on the home page. Running the server behind a reverse proxy would bypass it, so moving to hosting requires replacing this model first.

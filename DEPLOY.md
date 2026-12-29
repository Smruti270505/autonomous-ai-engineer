# Deploy with user accounts

## 1. Supabase (accounts and files)
1. Create a free project at https://supabase.com.
2. SQL Editor > New query: paste all of `supabase/schema.sql` and press Run (once).
3. Authentication > Sign In / Providers > Email: turn **Confirm email** off and save.
4. Copy the **Project URL** and the **publishable (anon) key** from Project Settings.
   Never use the secret / service_role key anywhere in this app.

## 2. Push the code to GitHub

## 3. Render (backend) > Environment
| Name | Value |
|---|---|
| SUPABASE_URL | your Project URL |
| SUPABASE_KEY | your publishable (anon) key |
| LLM_PROVIDER | groq |
| GROQ_API_KEY | your Groq key |
| FRONTEND_ORIGIN | your Vercel URL, no / at the end |

Delete APP_PASSWORD. Then Manual Deploy > Deploy latest commit.

## 4. Vercel (frontend) > Settings > Environment Variables
| Name | Value |
|---|---|
| NEXT_PUBLIC_API_URL | your Render URL |
| NEXT_PUBLIC_SUPABASE_URL | your Project URL |
| NEXT_PUBLIC_SUPABASE_ANON_KEY | your publishable (anon) key |

Then Deployments > latest > Redeploy.

## Limits
- 30 AI requests per user per day, 300 for everyone (edit `use_ai_quota` in schema.sql).
- 100 files per user. Running code is turned off.
- No email verification and no "forgot password" yet.
- A free Supabase project pauses after a week without use; resume it in the dashboard.

import Link from "next/link";
import type { ReactNode } from "react";
import { PageHead, Section } from "@/components/v1/ui";

// Public page. No data and no API calls, so it works logged out. Plain English for IT staff.

function Term({ word, children }: { word: string; children: string }) {
  return (
    <li className="text-[14px] leading-relaxed">
      <span className="font-semibold">{word}</span>: {children}
    </li>
  );
}

function Step({ n, title, children }: { n: number; title: string; children: ReactNode }) {
  return (
    <section className="kv-card grid gap-4 md:grid-cols-[96px_1fr] md:gap-8 md:p-8">
      <p className="kv-big text-[56px] text-mute/50 md:text-[72px]" aria-hidden="true">
        {String(n).padStart(2, "0")}
      </p>
      <div className="space-y-4">
        <h2 className="kv-h2 text-[22px] md:text-[26px]">{title}</h2>
        <div className="space-y-3 text-[15px] leading-relaxed text-ink/80">{children}</div>
      </div>
    </section>
  );
}

export default function GuidePage() {
  return (
    <div className="space-y-8">
      <PageHead
        eyebrow="Cleanup guide"
        title="How to clean a hacked site"
        lede="This guide is for IT staff at government offices, colleges and universities whose website has been hacked. Follow the steps in order. If you are not sure about a step, ask your web vendor or the national incident team before you change anything."
      />

      <Section label="Know the signs" title="What these hacks usually look like">
        <div className="kv-card-ink space-y-4 md:p-8">
          <ul className="space-y-4 text-[15px] leading-relaxed">
            <li>
              <span className="kv-h3 mr-1 text-signal">Cloaking.</span>
              The attacker shows a different page to different visitors. Google&apos;s search robot sees pages about
              gambling or betting, but your staff and other visitors see a &quot;404 not found&quot; error. That is why the
              site looks fine when you open it.
            </li>
            <li>
              <span className="kv-h3 mr-1 text-signal">Redirects from Google.</span>
              Some visitors who arrive from a Google search, often on a phone, are sent to a gambling site.
            </li>
            <li>
              <span className="kv-h3 mr-1 text-signal">Planted text.</span>
              Spam words and links are added to pages that you never wrote, often in hidden parts of the page.
            </li>
          </ul>
          <p className="border-t border-line-ink pt-4 text-[15px] text-mute-ink">
            Do not open the spam links. Copy their addresses into a note and report them instead.
          </p>
        </div>
      </Section>

      <Section label="Steps" title="Work through them in order">
        <div className="space-y-4">
          <Step n={1} title="Take a backup first">
            <p>
              Copy the whole website and its database to a safe place, such as a separate drive or a backup service. Do
              this before you change anything. If something goes wrong later, the backup lets you go back.
            </p>
            <p>A backup of a hacked site is still useful evidence. Keep it offline and do not put it back online.</p>
          </Step>

          <Step n={2} title="Find the spam">
            <ul className="list-disc space-y-2 pl-5">
              <li>
                On Google, search for this operator, using your own domain:
                <pre className="kv-term mt-2 overflow-x-auto">site:yourdomain.gov.in</pre>
                Look for results with gambling, betting, casino or loan words that your site never used.
              </li>
              <li>
                Open Google Search Console (a free Google tool for site owners). Check the list of owners and the list
                of sitemaps for anything you do not recognise.
              </li>
              <li>Search Google for the words you found, with your domain name. This shows which pages are affected.</li>
            </ul>
          </Step>

          <Step n={3} title="Look for changed files">
            <p>
              Attackers often change a few key files so that the spam comes back after a clean-up. Compare these with a
              clean copy from your vendor or an earlier backup:
            </p>
            <ul className="list-disc space-y-2 pl-5">
              <li>
                <span className="font-semibold">.htaccess</span>: a settings file for the web server. Look for redirect
                rules you did not write.
              </li>
              <li>
                <span className="font-semibold">index.php</span> and other main page files in the site&apos;s top folder.
              </li>
              <li>
                <span className="font-semibold">wp-config.php</span>: the main settings file of WordPress sites. Look for
                code you do not recognise.
              </li>
              <li>
                <span className="font-semibold">Unknown PHP files</span> inside upload folders. Uploads should hold
                pictures and documents, not code.
              </li>
              <li>
                <span className="font-semibold">Cron jobs</span>: scheduled tasks on the server that can put spam back.
                Ask your hosting provider to list them.
              </li>
            </ul>
            <p>Do not delete a file until you have saved a copy of it.</p>
          </Step>

          <Step n={4} title="Remove unknown admin users">
            <p>
              An <span className="font-semibold">admin user</span> is an account that can change everything on the site.
              Open the user list in your site&apos;s control panel and delete any admin account that your team does not
              know. Keep a list of the accounts you removed.
            </p>
          </Step>

          <Step n={5} title="Update the CMS and plugins">
            <p>
              The <span className="font-semibold">CMS</span> (content management system) is the software that runs the
              site, such as WordPress or Joomla. A <span className="font-semibold">plugin</span> is an add-on to it. Old
              versions have known holes. Update the CMS and every plugin to the latest version, and delete the plugins
              you do not use.
            </p>
          </Step>

          <Step n={6} title="Change all passwords and keys">
            <p>Change, in this order:</p>
            <ul className="list-disc space-y-2 pl-5">
              <li>Passwords for every admin, editor and hosting account.</li>
              <li>
                The database password, and the <span className="font-semibold">secret keys</span> in the settings file
                (random codes the site uses to keep logins safe).
              </li>
              <li>FTP and SSH passwords (ways to upload and log in to the server).</li>
            </ul>
            <p>Use a long, unique password for each account. Do not reuse passwords across systems.</p>
          </Step>

          <Step n={7} title="Remove fake Search Console owners and sitemaps">
            <p>
              Attackers sometimes add their own owners in Search Console, or add a sitemap (a list of pages for Google)
              that points to spam. Remove any owner and any sitemap you do not recognise. Keep only your own team.
            </p>
          </Step>

          <Step n={8} title="Ask Google to remove the spam pages">
            <p>
              In Search Console, use the <span className="font-semibold">Removals</span> tool to ask Google to drop the
              spam addresses from search results. Also use the URL inspection tool and ask for a new check of the clean
              pages.
            </p>
            <p>
              Removal can take days or weeks. Keep the spam pages returning a 404 or 410 (&quot;gone&quot;) error.
            </p>
          </Step>

          <Step n={9} title="Ask Kavach to re-check the site">
            <p>
              Once the steps above are done, ask Kavach to check the site again. Your site is marked as cleaned only when
              a full check finds no spam.
            </p>
            <p>
              Kavach can check a single link on the{" "}
              <Link href="/check" className="kv-link">
                Check a link
              </Link>{" "}
              page. The watchlist page has a &quot;Re-check now&quot; button for sites that are already listed.
            </p>
          </Step>

          <Step n={10} title="Report the incident to CERT-In">
            <p>
              CERT-In is India&apos;s national computer emergency response team. Report every hacked government or
              education site to them so they can help and track the problem. Email{" "}
              <a href="mailto:incident@cert-in.org.in" className="kv-link">
                incident@cert-in.org.in
              </a>
              . Include the site address, the date you found the problem, the spam addresses, and what you have already
              done.
            </p>
            <p>Keep a record of the date you reported it. You can mark that date on the Kavach watchlist.</p>
          </Step>
        </div>
      </Section>

      <Section label="Glossary" title="Words used in this guide">
        <div className="kv-card md:p-6">
          <ul className="grid gap-x-8 gap-y-3 md:grid-cols-2">
            <Term word="Backup">a saved copy of the site and its database.</Term>
            <Term word="Cloaking">showing different pages to search robots and to people.</Term>
            <Term word="Redirect">sending a visitor from one address to another without them choosing it.</Term>
            <Term word="Search Console">a free Google tool that shows how Google sees your site.</Term>
            <Term word="Sitemap">a list of pages on your site, given to Google to help it find them.</Term>
            <Term word="404 error">the page does not exist.</Term>
          </ul>
        </div>
      </Section>
    </div>
  );
}

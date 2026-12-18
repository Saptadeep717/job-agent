"""How a job is applied to, from its link: an ATS form `fill` can handle, or a manual site."""

from urllib.parse import urlparse

_ATS_HOSTS = {"greenhouse.io": "Greenhouse", "lever.co": "Lever", "ashbyhq.com": "Ashby"}
# Job sites (often reached via Google Jobs / Monid): you apply on the site itself.
_JOB_SITES = {
    "wellfound.com": "Wellfound", "instahyre.com": "Instahyre", "cutshort.io": "Cutshort",
    "shine.com": "Shine", "foundit.in": "foundit", "bebee.com": "BeBee",
    "glassdoor.": "Glassdoor", "hirist.": "Hirist", "iimjobs.com": "iimjobs",
    "internshala.com": "Internshala", "apna.co": "apna", "jobrapido.": "Jobrapido",
    "jobleads.": "JobLeads", "simplyhired.": "SimplyHired", "kitjob.": "KitJob",
    "talent500.": "Talent500", "uplers.com": "Uplers", "hiredoor.": "HireDoor",
}  # fmt: skip


def application_channel(link: str) -> str:
    host = urlparse(link).netloc.lower()
    for suffix, name in _ATS_HOSTS.items():
        if host.endswith(suffix):
            return f"{name} form on the company board (form filling: step 8)"
    if "linkedin.com" in host:
        return "LinkedIn - apply manually (Easy Apply is never automated)"
    if "naukri.com" in host:
        return "Naukri - apply manually"
    if "indeed." in host:
        return "Indeed - follow through to the company site"
    for part, name in _JOB_SITES.items():
        if part in host:
            return f"{name} job site - apply there manually (may need an account)"
    return "company careers site"


def how_to_apply(link: str | None) -> str:
    """Short label for the tracker: which jobs are quick (`fill`) and which are manual."""
    if not link:
        return ""
    channel = application_channel(link)
    name = channel.split()[0]
    if name in _ATS_HOSTS.values():
        return f"Form ({name}) - fill works"
    if channel.startswith("company careers site"):
        return "Company site - manual"
    if name == "Indeed":
        return "Indeed - via company site"
    return f"{name} - manual"

"""The request's side of the long lists: a Listing reads sort column, direction, search and page from the address, checked against its own columns."""
from flask import request, url_for

from app import tables
from app.extensions import db


class Listing:
    """One list of a page. `columns`: {key: expressions to order by, or (expressions, "desc") for columns that
    start with the largest value}; `search`: text expressions, or functions that get `match` and return a
    condition (for texts in other tables); `then`: the order within equal values."""

    def __init__(self, prefix, columns, default, search=(), then=(), anchor="", per_page=tables.PER_PAGE, sizes=None):
        self.prefix, self.anchor, self.per_page, self.sizes = prefix, anchor, per_page, sizes
        if sizes:  # the rows per page the person chose (_listing.html, pager), else the first size
            wanted = request.args.get(f"{prefix}_n", type=int)
            self.per_page = wanted if wanted in sizes else sizes[0]
        self.columns, self.first_dir = {}, {}
        for name, spec in columns.items():
            exprs, first = spec if isinstance(spec, tuple) and spec[-1] in ("asc", "desc") else (spec, "asc")
            self.columns[name] = list(exprs) if isinstance(exprs, (list, tuple)) else [exprs]
            self.first_dir[name] = first
        self.search, self.then = list(search), list(then)
        sort = request.args.get(f"{prefix}_sort", "")
        self.sort = sort if sort in self.columns else default
        direction = request.args.get(f"{prefix}_dir", "")
        self.dir = direction if direction in ("asc", "desc") else self.first_dir[self.sort]
        self.q = " ".join(request.args.get(f"{prefix}_q", "").split())[:100]
        self.page = max(request.args.get(f"{prefix}_page", 1, type=int) or 1, 1)
        self.total, self.pages = 0, 1

    def rows(self, query):
        """The rows of the current page of this select, filtered and ordered."""
        for word in self.q.split()[:tables.MAX_WORDS]:
            needle = tables.text_key(word)

            def match(expr, needle=needle):
                return tables.key(expr).contains(needle, autoescape=True)

            query = query.where(db.or_(*[s(match) if callable(s) else match(s) for s in self.search]))
        self.total = db.session.scalar(db.select(db.func.count()).select_from(query.order_by(None).subquery())) or 0
        self.pages = max(-(-self.total // self.per_page), 1)
        self.page = min(self.page, self.pages)
        order = [(e.desc() if self.dir == "desc" else e.asc()).nulls_last() for e in self.columns[self.sort]]
        return db.session.execute(query.order_by(*order, *self.then).limit(self.per_page)
                                  .offset((self.page - 1) * self.per_page)).all()

    # --- for the templates (_listing.html) ---

    @property
    def first(self):
        return (self.page - 1) * self.per_page + 1 if self.total else 0

    @property
    def last(self):
        return min(self.page * self.per_page, self.total)

    def url(self, **changes):
        """This page with a changed state of this listing; the other listings of the page keep theirs."""
        # only the state of listings, as back_args: the address may carry anything, and names like _anchor or
        # _external mean something to url_for
        args = {k: v for k, v in request.args.items() if tables._STATE_KEY.match(k)}
        for name, value in changes.items():
            args[f"{self.prefix}_{name}"] = value
        if str(args.get(f"{self.prefix}_page")) == "1":
            args.pop(f"{self.prefix}_page")
        args = {k: v for k, v in args.items() if v not in ("", None)}
        return url_for(request.endpoint, **(request.view_args or {}), **args, _anchor=self.anchor or None)

    def sort_url(self, name):
        """A click on a column head: its first direction, or the other one when it is the current column."""
        direction = ("asc" if self.dir == "desc" else "desc") if name == self.sort else self.first_dir[name]
        return self.url(sort=name, dir=direction, page=None)

    def kept(self):
        """Everything else in the address, as hidden fields of the search form (a GET form drops the query
        of its action)."""
        own = (f"{self.prefix}_q", f"{self.prefix}_page")
        return [(k, v) for k, v in request.args.items() if k not in own]

    def page_numbers(self):
        """1 … 4 5 [6] 7 8 … 20; None stands for a gap."""
        wanted = sorted({1, self.pages, *range(max(self.page - 2, 1), min(self.page + 2, self.pages) + 1)})
        out = []
        for n in wanted:
            if out and n - out[-1] == 2:
                out.append(n - 1)
            elif out and n - out[-1] > 2:
                out.append(None)
            out.append(n)
        return out


class ListPage(Listing):
    """A list already in memory, cut into pages like a Listing (sizes, pager, url), without search. `sorts`:
    {key: function of an item, or (function, "desc")}; the column heads sort as in a Listing (sort_th), the
    default keeps the order given. Empty values (None, "") stay last in both directions."""

    def __init__(self, prefix, items, anchor="", sizes=tables.ROW_SIZES, sorts=None, default=None):
        sorts = sorts or {}
        columns = {"none": [db.literal(0)]}
        for name, spec in sorts.items():
            columns[name] = ([db.literal(0)], spec[1]) if isinstance(spec, tuple) else [db.literal(0)]
        super().__init__(prefix, columns, default or "none", anchor=anchor, sizes=sizes)
        if self.sort in sorts:
            spec = sorts[self.sort]
            func = spec[0] if isinstance(spec, tuple) else spec
            keyed = [(func(item), item) for item in items]
            given = [pair for pair in keyed if pair[0] not in (None, "")]
            empty = [item for value, item in keyed if value in (None, "")]
            given.sort(key=lambda pair: pair[0], reverse=self.dir == "desc")  # stable: equal values keep their order
            items = [item for _, item in given] + empty
        self.total = len(items)
        self.pages = max(-(-self.total // self.per_page), 1)
        self.page = min(self.page, self.pages)
        self.items = items[(self.page - 1) * self.per_page:self.page * self.per_page]

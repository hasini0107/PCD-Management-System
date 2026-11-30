import math
from app.config import DEFAULT_PAGE_SIZE


class Pagination:
    """Helper class providing pagination mechanics for lists and tables."""

    def __init__(self, page: int, per_page: int, total: int):
        self.page = max(1, page)
        self.per_page = max(1, per_page)
        self.total = max(0, total)
        self.total_pages = max(1, math.ceil(self.total / self.per_page))

        # Clamp page to total_pages if exceeded
        if self.page > self.total_pages and self.total > 0:
            self.page = self.total_pages

        self.offset = (self.page - 1) * self.per_page
        self.has_prev = self.page > 1
        self.has_next = self.page < self.total_pages
        self.prev_num = self.page - 1 if self.has_prev else None
        self.next_num = self.page + 1 if self.has_next else None

    def iter_pages(self, left_edge=2, left_current=2, right_current=3, right_edge=2):
        """Yield page numbers with None representing ellipsis gaps."""
        last = 0
        for num in range(1, self.total_pages + 1):
            if (
                num <= left_edge
                or (num > self.page - left_current - 1 and num < self.page + right_current)
                or num > self.total_pages - right_edge
            ):
                if last + 1 != num:
                    yield None
                yield num
                last = num


def get_pagination_params(req, default_size=DEFAULT_PAGE_SIZE):
    """Safely extract page and per_page integers from request query string."""
    try:
        page = int(req.args.get("page", 1))
        if page < 1:
            page = 1
    except (ValueError, TypeError):
        page = 1

    try:
        per_page = int(req.args.get("per_page", default_size))
        if per_page < 1 or per_page > 100:
            per_page = default_size
    except (ValueError, TypeError):
        per_page = default_size

    return page, per_page

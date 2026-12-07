"""Release HTTP/planner read transactions before local embeddings/vector I/O."""


class DetachedSemanticSearch:
    def __init__(self, session, search):
        self.session = session
        self.delegate = search

    def search(self, *args, **kwargs):
        # Planning repositories have already materialized immutable DTOs. The
        # remaining semantic/ranking work performs no SQL or ORM lazy loading.
        if self.session.new or self.session.dirty or self.session.deleted:
            raise RuntimeError("Semantic generation requires a clean read session")
        self.session.rollback()
        return self.delegate.search(*args, **kwargs)


def detached_search(session, search):
    return DetachedSemanticSearch(session, search) if search is not None else None

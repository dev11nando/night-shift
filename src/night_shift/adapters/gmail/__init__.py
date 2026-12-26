"""Gmail pela API oficial, só com a biblioteca HTTP que o projeto já usa."""


class GmailError(Exception):
    """O Gmail respondeu com erro; a mensagem pode ir para a tela."""


class GmailDisconnected(GmailError):
    """Sem autorização válida: precisa ligar o Gmail de novo."""


class GmailUnreachable(GmailError):
    """Sem resposta clara: o pedido pode ou não ter sido feito."""

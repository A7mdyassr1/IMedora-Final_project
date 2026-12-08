import 'ticket.dart';

/// UI depends on this interface only.
/// MockTicketRepository (demo) / ApiTicketRepository (backend).
abstract class TicketRepository {
  /// `POST /tickets`. Never retried automatically. Throws [NotFoundFailure]
  /// if the device is unknown; a [Failure] with status 400 for an archived
  /// device or an inactive hospital.
  Future<Ticket> createTicket(NewTicketRequest request);

  /// One photo per call, after [createTicket]. Throws [ConflictFailure]
  /// (`attachment_limit_reached`: max 3) and 413 / 415 failures.
  Future<TicketAttachment> uploadTicketPhoto(String ticketId, String filePath);

  /// Own photos (reporter, assignees); engineers and admins any photo.
  Future<void> deleteAttachment(String attachmentId);

  /// Tickets reported by the signed-in user, newest first.
  Future<List<Ticket>> getMyTickets();

  /// Tickets of one device, newest first. Department users see only their
  /// own; a limited-view device answers 404.
  Future<List<Ticket>> getTicketsForDevice(String deviceId);

  /// With timeline and photos. Throws [NotFoundFailure] if unknown.
  Future<Ticket> getTicketById(String id);

  /// The reporter cancels their own ticket (open, nobody assigned).
  /// Returns the updated ticket. Throws [ForbiddenFailure] / [ConflictFailure]
  /// when that is no longer allowed: reload the ticket.
  Future<Ticket> cancelTicket(String id);
}

/// `StaffMember` from `GET /staff`: a technician or biomedical engineer who
/// can be assigned to tickets of their hospital, with their workload.
class StaffMember {
  const StaffMember({
    required this.id,
    required this.fullName,
    required this.email,
    required this.role,
    required this.hospitalId,
    required this.hospitalName,
    required this.openAssignments,
    this.departmentId,
    this.departmentName,
  });
  final String id;
  final String fullName;
  final String email;

  /// `technician` or `biomedical_engineer`.
  final String role;
  final String hospitalId;
  final String hospitalName;
  final String? departmentId;
  final String? departmentName;

  /// Active assignments on tickets not yet resolved, closed or cancelled.
  final int openAssignments;

  String get roleLabel =>
      role == 'biomedical_engineer' ? 'Biomedical engineer' : 'Technician';
}

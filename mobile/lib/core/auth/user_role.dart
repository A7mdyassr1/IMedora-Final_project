/// Backend roles (`user.role`). Navigation and action hints are computed
/// from this; the server always has the final word (403 / 404 / 409).
enum UserRole {
  departmentUser('department_user'),
  technician('technician'),
  biomedicalEngineer('biomedical_engineer'),
  admin('admin'),

  /// A role this app version does not know: treated with the least rights.
  unknown('');

  const UserRole(this.apiValue);
  final String apiValue;

  static UserRole fromApi(String? value) {
    for (final r in values) {
      if (r != unknown && r.apiValue == value) return r;
    }
    return unknown;
  }

  /// Technicians, biomedical engineers and admins.
  bool get isTechnicalStaff =>
      this == technician || this == biomedicalEngineer || this == admin;

  /// Engineers and admins: triage, corrections, device status, QA, risk.
  bool get canManage => this == biomedicalEngineer || this == admin;
}

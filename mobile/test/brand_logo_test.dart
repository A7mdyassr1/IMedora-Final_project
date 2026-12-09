import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:imedora_mobile/core/widgets/brand_logo.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  test('the logo images are packaged with the app', () async {
    for (final a in [
      BrandLogo.logoAsset,
      BrandLogo.iconAsset,
      'assets/brand/2.0x/imedora_logo.png',
      'assets/brand/3.0x/imedora_logo.png',
    ]) {
      final data = await rootBundle.load(a);
      // PNG signature.
      expect(data.buffer.asUint8List().sublist(1, 4), 'PNG'.codeUnits,
          reason: a);
    }
  });
}

<?php
/**
 * Plugin Name: DiluxOne offline tests
 * Description: A plugin's tests never reach the internet (DiluxOne/.github #1147, #1211). Mounted by kinds/wordpress-plugin/offline-setup.sh, never shipped.
 *
 * Every outgoing request of WordPress (WP_Http, so wp_remote_*, download_url,
 * the updaters) to a host other than the site's own, the local hosts and the
 * repository's `test-hosts` gets a WP_Error `dx_offline` instead of the
 * network. The hosts come from wp-content/dx-offline/hosts, a folder the
 * script mounts beside this file. While wp-content/dx-offline/setup exists
 * (from `offline-setup.sh apply` until `offline-setup.sh block`, that is
 * during `npx wp-env start`), WP-CLI alone keeps the network, for the
 * repository's own setup in .wp-env.json's lifecycleScripts.afterStart
 * (languages, a plugin from wordpress.org). A response a test supplies through
 * the same filter goes through untouched.
 *
 * @package DiluxOne
 */

/**
 * The hosts a request may reach: the local ones, the site's own and the
 * repository's `test-hosts`.
 *
 * @return string[]
 */
function dx_offline_hosts() {
	$hosts = array( 'localhost', '127.0.0.1' );
	$file  = WP_CONTENT_DIR . '/dx-offline/hosts';
	if ( is_readable( $file ) ) {
		$hosts = array_merge( $hosts, array_map( 'trim', (array) file( $file, FILE_IGNORE_NEW_LINES | FILE_SKIP_EMPTY_LINES ) ) );
	}
	foreach ( array( home_url(), site_url() ) as $url ) {
		$hosts[] = strtolower( (string) wp_parse_url( $url, PHP_URL_HOST ) );
	}
	return array_values( array_unique( array_filter( $hosts ) ) );
}

add_filter(
	'pre_http_request',
	static function ( $pre, $args, $url ) {
		if ( false !== $pre ) {
			return $pre;
		}
		if ( defined( 'WP_CLI' ) && WP_CLI && file_exists( WP_CONTENT_DIR . '/dx-offline/setup' ) ) {
			return $pre;
		}
		$host = strtolower( (string) wp_parse_url( $url, PHP_URL_HOST ) );
		if ( '' === $host || in_array( $host, dx_offline_hosts(), true ) ) {
			return $pre;
		}
		return new WP_Error( 'dx_offline', sprintf( 'The tests never reach the internet: a request to %s is blocked. A host the tests need goes in test-hosts of .github/review-policy.yml.', $host ) );
	},
	PHP_INT_MAX,
	3
);
